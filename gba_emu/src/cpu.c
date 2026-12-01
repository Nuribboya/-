/* ARM7TDMI CPU: ARM(32비트) + Thumb(16비트) 명령어 인터프리터.
 *
 * 파이프라인은 흉내만 낸다: 명령을 실행하는 동안 r[15] 는 "현재 명령 주소 + 8(ARM) / +4(Thumb)" 이고,
 * 명령이 PC 를 바꾸지 않았으면 끝난 뒤 다음 명령 주소로 맞춘다.
 */
#include "gba.h"

#include <stdio.h>

void hle_swi(GBA *g, uint32_t num); /* bios_hle.c */

/* ---- 레지스터 뱅크 ---------------------------------------------------- */
static int bank_index(uint32_t mode) {
    switch (mode & 0x1F) {
    case MODE_FIQ: return 1;
    case MODE_IRQ: return 2;
    case MODE_SVC: return 3;
    case MODE_ABT: return 4;
    case MODE_UND: return 5;
    default: return 0; /* USR, SYS */
    }
}

void cpu_set_mode(Cpu *c, uint32_t mode) {
    uint32_t old = c->cpsr & 0x1F;
    mode &= 0x1F;
    if (old == mode) return;
    int ob = bank_index(old), nb = bank_index(mode);
    int ofiq = old == MODE_FIQ, nfiq = mode == MODE_FIQ;
    /* 현재 값 저장 */
    for (int i = 0; i < 5; i++) c->bank_r8_12[ofiq][i] = c->r[8 + i];
    c->bank_r13_14[ob][0] = c->r[13];
    c->bank_r13_14[ob][1] = c->r[14];
    /* 새 모드 값 불러오기 */
    for (int i = 0; i < 5; i++) c->r[8 + i] = c->bank_r8_12[nfiq][i];
    c->r[13] = c->bank_r13_14[nb][0];
    c->r[14] = c->bank_r13_14[nb][1];
    c->cpsr = (c->cpsr & ~0x1Fu) | mode;
}

static inline bool has_spsr(Cpu *c) {
    uint32_t m = c->cpsr & 0x1F;
    return m != MODE_USR && m != MODE_SYS;
}

static inline uint32_t get_spsr(Cpu *c) { return has_spsr(c) ? c->spsr[bank_index(c->cpsr)] : c->cpsr; }

static void set_cpsr(Cpu *c, uint32_t v) {
    cpu_set_mode(c, v & 0x1F);
    c->cpsr = v;
}

static inline void write_pc(Cpu *c, uint32_t v) {
    c->r[15] = v;
    c->branched = true;
    c->pipe_valid = false; /* 분기하면 미리 가져온 명령은 버린다 */
}

static inline void write_reg(Cpu *c, int rd, uint32_t v) {
    if (rd == 15) {
        bool thumb = c->cpsr & FLAG_T;
        write_pc(c, v & (thumb ? ~1u : ~3u));
    } else {
        c->r[rd] = v;
    }
}

void cpu_reset(GBA *g, bool skip_bios) {
    Cpu *c = &g->cpu;
    *c = (Cpu){0};
    c->cpsr = MODE_SVC | FLAG_I | FLAG_F;
    if (skip_bios) {
        /* 실제 BIOS 가 부팅을 끝낸 직후 상태 */
        cpu_set_mode(c, MODE_IRQ); c->r[13] = 0x03007FA0;
        cpu_set_mode(c, MODE_SVC); c->r[13] = 0x03007FE0;
        cpu_set_mode(c, MODE_SYS); c->r[13] = 0x03007F00;
        c->cpsr = MODE_SYS;
        c->r[15] = 0x08000000;
    } else {
        c->r[15] = 0;
    }
}

/* ---- 플래그/연산 도우미 ------------------------------------------------ */
static inline void set_nz(Cpu *c, uint32_t v) {
    c->cpsr = (c->cpsr & ~(FLAG_N | FLAG_Z)) | (v & FLAG_N) | (v == 0 ? FLAG_Z : 0);
}
static inline void set_c(Cpu *c, bool on) { c->cpsr = on ? c->cpsr | FLAG_C : c->cpsr & ~FLAG_C; }
static inline void set_v(Cpu *c, bool on) { c->cpsr = on ? c->cpsr | FLAG_V : c->cpsr & ~FLAG_V; }
static inline uint32_t carry(Cpu *c) { return (c->cpsr >> 29) & 1; }

/* a + b + cin, 플래그 갱신 여부 선택 */
static uint32_t add_with_carry(Cpu *c, uint32_t a, uint32_t b, uint32_t cin, bool set) {
    uint64_t r = (uint64_t)a + b + cin;
    uint32_t res = (uint32_t)r;
    if (set) {
        set_nz(c, res);
        set_c(c, r >> 32);
        set_v(c, (~(a ^ b) & (a ^ res)) >> 31);
    }
    return res;
}

static bool cond_pass(Cpu *c, uint32_t cond) {
    uint32_t f = c->cpsr;
    bool n = f & FLAG_N, z = f & FLAG_Z, cf = f & FLAG_C, v = f & FLAG_V;
    switch (cond) {
    case 0x0: return z;
    case 0x1: return !z;
    case 0x2: return cf;
    case 0x3: return !cf;
    case 0x4: return n;
    case 0x5: return !n;
    case 0x6: return v;
    case 0x7: return !v;
    case 0x8: return cf && !z;
    case 0x9: return !cf || z;
    case 0xA: return n == v;
    case 0xB: return n != v;
    case 0xC: return !z && n == v;
    case 0xD: return z || n != v;
    case 0xE: return true;
    default: return false;
    }
}

/* 배럴 시프터. imm=true 면 즉시값 시프트(0 의 특별 의미 적용) */
static uint32_t shift(Cpu *c, int type, uint32_t v, uint32_t amount, bool imm, uint32_t *cout) {
    *cout = carry(c);
    switch (type) {
    case 0: /* LSL */
        if (amount == 0) return v;
        if (amount < 32) { *cout = (v >> (32 - amount)) & 1; return v << amount; }
        *cout = amount == 32 ? v & 1 : 0;
        return 0;
    case 1: /* LSR */
        if (imm && amount == 0) amount = 32;
        if (amount == 0) return v;
        if (amount < 32) { *cout = (v >> (amount - 1)) & 1; return v >> amount; }
        *cout = amount == 32 ? v >> 31 : 0;
        return 0;
    case 2: /* ASR */
        if (imm && amount == 0) amount = 32;
        if (amount == 0) return v;
        if (amount < 32) { *cout = (v >> (amount - 1)) & 1; return (uint32_t)((int32_t)v >> amount); }
        *cout = v >> 31;
        return (v >> 31) ? 0xFFFFFFFF : 0;
    default: /* ROR / RRX */
        if (imm && amount == 0) { /* RRX */
            *cout = v & 1;
            return (carry(c) << 31) | (v >> 1);
        }
        if (amount == 0) return v;
        amount &= 31;
        if (amount == 0) { *cout = v >> 31; return v; }
        *cout = (v >> (amount - 1)) & 1;
        return (v >> amount) | (v << (32 - amount));
    }
}

static inline uint32_t ror32(uint32_t v, uint32_t n) {
    n &= 31;
    return n ? (v >> n) | (v << (32 - n)) : v;
}

/* 정렬 안 된 워드 읽기: 정렬된 워드를 읽고 회전 (ARM7 동작) */
static inline uint32_t read32_rot(GBA *g, uint32_t addr) {
    return ror32(bus_read32(g, addr & ~3u), (addr & 3) * 8);
}

/* 곱셈 사이클 근사 */
static int mul_cycles(uint32_t rs) {
    if ((rs >> 8) == 0 || (rs >> 8) == 0xFFFFFF) return 1;
    if ((rs >> 16) == 0 || (rs >> 16) == 0xFFFF) return 2;
    if ((rs >> 24) == 0 || (rs >> 24) == 0xFF) return 3;
    return 4;
}

/* ---- 예외 진입 --------------------------------------------------------- */
static void enter_exception(GBA *g, uint32_t mode, uint32_t vector, uint32_t lr) {
    Cpu *c = &g->cpu;
    uint32_t old = c->cpsr;
    cpu_set_mode(c, mode);
    c->spsr[bank_index(mode)] = old;
    c->r[14] = lr;
    c->cpsr = (c->cpsr & ~FLAG_T) | FLAG_I;
    write_pc(c, vector);
}

static void do_swi(GBA *g, uint32_t comment, uint32_t return_addr) {
    if (g->has_bios) {
        enter_exception(g, MODE_SVC, 0x08, return_addr);
    } else {
        hle_swi(g, comment);
    }
}

void cpu_check_irq(GBA *g) {
    Cpu *c = &g->cpu;
    uint16_t ie = io_get16(g, 0x200), iflag = io_get16(g, 0x202);
    if (ie & iflag) c->halted = false;
    if (!(io_get16(g, 0x208) & 1) || !(ie & iflag) || (c->cpsr & FLAG_I)) return;
    /* r[15] = 다음에 실행할 명령. IRQ 핸들러는 SUBS PC, LR, #4 로 돌아오므로 +4 */
    enter_exception(g, MODE_IRQ, 0x18, c->r[15] + 4);
    c->branched = false;
}

/* ---- ARM 명령어 -------------------------------------------------------- */
static int arm_data_processing(GBA *g, uint32_t op) {
    Cpu *c = &g->cpu;
    int opcode = (op >> 21) & 0xF;
    bool s = op & (1 << 20);
    int rn = (op >> 16) & 0xF, rd = (op >> 12) & 0xF;
    uint32_t op2, sc;
    int cycles = 1;
    uint32_t rn_val = c->r[rn];

    if (op & (1 << 25)) {
        uint32_t rot = ((op >> 8) & 0xF) * 2;
        op2 = ror32(op & 0xFF, rot);
        sc = rot ? op2 >> 31 : carry(c);
    } else {
        int rm = op & 0xF, type = (op >> 5) & 3;
        uint32_t rm_val = c->r[rm];
        if (op & (1 << 4)) { /* 레지스터 지정 시프트: PC 는 +12 로 읽힘 */
            uint32_t amount = c->r[(op >> 8) & 0xF] & 0xFF;
            if (rm == 15) rm_val += 4;
            if (rn == 15) rn_val += 4;
            op2 = shift(c, type, rm_val, amount, false, &sc);
            cycles++;
        } else {
            op2 = shift(c, type, rm_val, (op >> 7) & 0x1F, true, &sc);
        }
    }

    uint32_t res = 0;
    bool logical = false, write = true;
    switch (opcode) {
    case 0x0: res = rn_val & op2; logical = true; break;            /* AND */
    case 0x1: res = rn_val ^ op2; logical = true; break;            /* EOR */
    case 0x2: res = add_with_carry(c, rn_val, ~op2, 1, s && rd != 15); break;  /* SUB */
    case 0x3: res = add_with_carry(c, op2, ~rn_val, 1, s && rd != 15); break;  /* RSB */
    case 0x4: res = add_with_carry(c, rn_val, op2, 0, s && rd != 15); break;   /* ADD */
    case 0x5: res = add_with_carry(c, rn_val, op2, carry(c), s && rd != 15); break; /* ADC */
    case 0x6: res = add_with_carry(c, rn_val, ~op2, carry(c), s && rd != 15); break; /* SBC */
    case 0x7: res = add_with_carry(c, op2, ~rn_val, carry(c), s && rd != 15); break; /* RSC */
    case 0x8: res = rn_val & op2; logical = true; write = false; break; /* TST */
    case 0x9: res = rn_val ^ op2; logical = true; write = false; break; /* TEQ */
    case 0xA: res = add_with_carry(c, rn_val, ~op2, 1, true); write = false; break; /* CMP */
    case 0xB: res = add_with_carry(c, rn_val, op2, 0, true); write = false; break;  /* CMN */
    case 0xC: res = rn_val | op2; logical = true; break;            /* ORR */
    case 0xD: res = op2; logical = true; break;                     /* MOV */
    case 0xE: res = rn_val & ~op2; logical = true; break;           /* BIC */
    case 0xF: res = ~op2; logical = true; break;                    /* MVN */
    }
    if (s && logical && (rd != 15 || !write)) { set_nz(c, res); set_c(c, sc); }
    if (!write && s && rd == 15) set_cpsr(c, get_spsr(c)); /* 옛 ARM 방식 TSTP/CMPP: SPSR 복원, 분기는 안 함 */

    if (write) {
        if (rd == 15 && s) {
            /* 예외에서 복귀: CPSR = SPSR */
            uint32_t spsr = get_spsr(c);
            set_cpsr(c, spsr);
            write_pc(c, res & ((c->cpsr & FLAG_T) ? ~1u : ~3u));
            cycles += 2;
        } else {
            write_reg(c, rd, res);
            if (rd == 15) cycles += 2;
        }
    }
    return cycles;
}

static int arm_psr_transfer(GBA *g, uint32_t op) {
    Cpu *c = &g->cpu;
    bool use_spsr = op & (1 << 22);
    if (!(op & (1 << 21))) { /* MRS */
        c->r[(op >> 12) & 0xF] = use_spsr ? get_spsr(c) : c->cpsr;
        return 1;
    }
    /* MSR */
    uint32_t v = (op & (1 << 25)) ? ror32(op & 0xFF, ((op >> 8) & 0xF) * 2) : c->r[op & 0xF];
    uint32_t mask = 0;
    if (op & (1 << 19)) mask |= 0xFF000000;
    if (op & (1 << 16)) mask |= 0x000000FF;
    if (op & (1 << 17)) mask |= 0x0000FF00;
    if (op & (1 << 18)) mask |= 0x00FF0000;
    if (use_spsr) {
        if (has_spsr(c)) {
            int b = bank_index(c->cpsr);
            c->spsr[b] = (c->spsr[b] & ~mask) | (v & mask);
        }
    } else {
        if ((c->cpsr & 0x1F) == MODE_USR) mask &= 0xFF000000; /* 사용자 모드는 플래그만 */
        uint32_t nv = (c->cpsr & ~mask) | (v & mask);
        nv = (nv & ~FLAG_T) | (c->cpsr & FLAG_T); /* MSR 로 Thumb 비트는 바꾸지 않음 */
        set_cpsr(c, nv);
    }
    return 1;
}

static int arm_multiply(GBA *g, uint32_t op) {
    Cpu *c = &g->cpu;
    int rd = (op >> 16) & 0xF, rn = (op >> 12) & 0xF, rs = (op >> 8) & 0xF, rm = op & 0xF;
    uint32_t res = c->r[rm] * c->r[rs];
    int cycles = 1 + mul_cycles(c->r[rs]);
    if (op & (1 << 21)) { res += c->r[rn]; cycles++; }
    c->r[rd] = res;
    if (op & (1 << 20)) set_nz(c, res);
    return cycles;
}

static int arm_multiply_long(GBA *g, uint32_t op) {
    Cpu *c = &g->cpu;
    int hi = (op >> 16) & 0xF, lo = (op >> 12) & 0xF, rs = (op >> 8) & 0xF, rm = op & 0xF;
    bool sign = op & (1 << 22), acc = op & (1 << 21);
    uint64_t res = sign ? (uint64_t)((int64_t)(int32_t)c->r[rm] * (int64_t)(int32_t)c->r[rs])
                        : (uint64_t)c->r[rm] * c->r[rs];
    if (acc) res += ((uint64_t)c->r[hi] << 32) | c->r[lo];
    c->r[lo] = (uint32_t)res;
    c->r[hi] = (uint32_t)(res >> 32);
    if (op & (1 << 20)) {
        c->cpsr = (c->cpsr & ~(FLAG_N | FLAG_Z)) | ((res >> 63) ? FLAG_N : 0) | (res == 0 ? FLAG_Z : 0);
    }
    return 2 + mul_cycles(c->r[rs]) + acc;
}

static int arm_swap(GBA *g, uint32_t op) {
    Cpu *c = &g->cpu;
    int rn = (op >> 16) & 0xF, rd = (op >> 12) & 0xF, rm = op & 0xF;
    uint32_t addr = c->r[rn];
    if (op & (1 << 22)) {
        uint8_t tmp = bus_read8(g, addr);
        bus_write8(g, addr, (uint8_t)c->r[rm]);
        write_reg(c, rd, tmp);
    } else {
        uint32_t tmp = read32_rot(g, addr);
        bus_write32(g, addr, c->r[rm]);
        write_reg(c, rd, tmp);
    }
    return 4;
}

static int arm_halfword_transfer(GBA *g, uint32_t op) {
    Cpu *c = &g->cpu;
    bool pre = op & (1 << 24), up = op & (1 << 23), wb = op & (1 << 21), load = op & (1 << 20);
    int rn = (op >> 16) & 0xF, rd = (op >> 12) & 0xF, sh = (op >> 5) & 3;
    uint32_t offset = (op & (1 << 22)) ? (((op >> 4) & 0xF0) | (op & 0xF)) : c->r[op & 0xF];
    uint32_t base = c->r[rn];
    uint32_t addr = pre ? (up ? base + offset : base - offset) : base;
    uint32_t wb_addr = up ? base + offset : base - offset;

    if (load) {
        uint32_t v;
        switch (sh) {
        case 1: v = ror32(bus_read16(g, addr & ~1u), (addr & 1) * 8); break;     /* LDRH */
        case 2: v = (uint32_t)(int8_t)bus_read8(g, addr); break;                 /* LDRSB */
        default:                                                                  /* LDRSH */
            v = (addr & 1) ? (uint32_t)(int8_t)bus_read8(g, addr)
                           : (uint32_t)(int16_t)bus_read16(g, addr);
            break;
        }
        if (!pre || wb) c->r[rn] = wb_addr;
        write_reg(c, rd, v);
        return rd == 15 ? 5 : 3;
    }
    uint32_t v = c->r[rd] + (rd == 15 ? 4 : 0);
    if (sh == 1) bus_write16(g, addr, (uint16_t)v);
    if (!pre || wb) c->r[rn] = wb_addr;
    return 2;
}

static int arm_single_transfer(GBA *g, uint32_t op) {
    Cpu *c = &g->cpu;
    bool pre = op & (1 << 24), up = op & (1 << 23), byte = op & (1 << 22), wb = op & (1 << 21), load = op & (1 << 20);
    int rn = (op >> 16) & 0xF, rd = (op >> 12) & 0xF;
    uint32_t offset;
    if (op & (1 << 25)) {
        uint32_t dummy;
        offset = shift(c, (op >> 5) & 3, c->r[op & 0xF], (op >> 7) & 0x1F, true, &dummy);
    } else {
        offset = op & 0xFFF;
    }
    uint32_t base = c->r[rn];
    uint32_t addr = pre ? (up ? base + offset : base - offset) : base;
    uint32_t wb_addr = up ? base + offset : base - offset;

    if (load) {
        uint32_t v = byte ? bus_read8(g, addr) : read32_rot(g, addr);
        if (!pre || wb) c->r[rn] = wb_addr;
        write_reg(c, rd, v);
        return rd == 15 ? 5 : 3;
    }
    uint32_t v = c->r[rd] + (rd == 15 ? 4 : 0);
    if (byte) bus_write8(g, addr, (uint8_t)v);
    else bus_write32(g, addr, v);
    if (!pre || wb) c->r[rn] = wb_addr;
    return 2;
}

static int arm_block_transfer(GBA *g, uint32_t op) {
    Cpu *c = &g->cpu;
    bool pre = op & (1 << 24), up = op & (1 << 23), s = op & (1 << 22), wb = op & (1 << 21), load = op & (1 << 20);
    int rn = (op >> 16) & 0xF;
    uint16_t list = op & 0xFFFF;
    uint32_t base = c->r[rn];
    int n = __builtin_popcount(list);
    uint32_t size = n ? n * 4u : 0x40;
    if (!list) list = 1 << 15; /* 빈 목록: PC 만 전송, 주소는 0x40 만큼 */

    uint32_t start, final = up ? base + size : base - size;
    if (up) start = pre ? base + 4 : base;
    else start = pre ? base - size : base - size + 4;

    /* S 비트: PC 를 읽지 않는 경우엔 사용자 모드 레지스터를 전송 */
    bool user_bank = s && !(load && (list & (1 << 15)));
    uint32_t old_mode = c->cpsr & 0x1F;
    if (user_bank) cpu_set_mode(c, MODE_USR);

    uint32_t addr = start;
    bool first = true;
    int cycles = n + 1;
    for (int i = 0; i < 16; i++) {
        if (!(list & (1 << i))) continue;
        if (load) {
            uint32_t v = bus_read32(g, addr & ~3u);
            if (i == 15) {
                if (s) set_cpsr(c, get_spsr(c));
                write_pc(c, v & ((c->cpsr & FLAG_T) ? ~1u : ~3u));
                cycles += 2;
            } else {
                c->r[i] = v;
            }
        } else {
            uint32_t v = c->r[i];
            if (i == 15) v += 4;
            if (i == rn && !first) v = final; /* 기준 레지스터가 처음이 아니면 갱신된 값이 저장됨 */
            bus_write32(g, addr & ~3u, v);
        }
        first = false;
        addr += 4;
    }
    if (user_bank) cpu_set_mode(c, old_mode);
    if (wb && !(load && (list & (1 << rn)))) c->r[rn] = final;
    return cycles;
}

static int arm_execute(GBA *g, uint32_t op) {
    Cpu *c = &g->cpu;
    if (!cond_pass(c, op >> 28)) return 1;

    if ((op & 0x0FFFFFF0) == 0x012FFF10) { /* BX */
        uint32_t t = c->r[op & 0xF];
        if (t & 1) { c->cpsr |= FLAG_T; write_pc(c, t & ~1u); }
        else { c->cpsr &= ~FLAG_T; write_pc(c, t & ~3u); }
        return 3;
    }
    if ((op & 0x0E000000) == 0x0A000000) { /* B / BL */
        int32_t off = (int32_t)(op << 8) >> 6;
        if (op & (1 << 24)) c->r[14] = c->cur_pc + 4;
        write_pc(c, c->r[15] + off);
        return 3;
    }
    if ((op & 0x0F000000) == 0x0F000000) { /* SWI */
        do_swi(g, (op >> 16) & 0xFF, c->cur_pc + 4);
        return 3;
    }
    if ((op & 0x0FC000F0) == 0x00000090) return arm_multiply(g, op);
    if ((op & 0x0F8000F0) == 0x00800090) return arm_multiply_long(g, op);
    if ((op & 0x0FB00FF0) == 0x01000090) return arm_swap(g, op);
    if ((op & 0x0E000090) == 0x00000090 && (op & 0x60)) return arm_halfword_transfer(g, op);
    if ((op & 0x0C000000) == 0x00000000) {
        int opcode = (op >> 21) & 0xF;
        if (opcode >= 0x8 && opcode <= 0xB && !(op & (1 << 20))) return arm_psr_transfer(g, op);
        return arm_data_processing(g, op);
    }
    if ((op & 0x0C000000) == 0x04000000) return arm_single_transfer(g, op);
    if ((op & 0x0E000000) == 0x08000000) return arm_block_transfer(g, op);

    /* 코프로세서/정의되지 않은 명령 */
    enter_exception(g, MODE_UND, 0x04, c->cur_pc + 4);
    return 3;
}

/* ---- Thumb 명령어 ------------------------------------------------------ */
static int thumb_alu(GBA *g, int op, int rd, int rs) {
    Cpu *c = &g->cpu;
    uint32_t a = c->r[rd], b = c->r[rs], res, sc;
    switch (op) {
    case 0x0: res = a & b; set_nz(c, res); c->r[rd] = res; break;          /* AND */
    case 0x1: res = a ^ b; set_nz(c, res); c->r[rd] = res; break;          /* EOR */
    case 0x2: case 0x3: case 0x4: case 0x7: {                               /* LSL LSR ASR ROR */
        int type = op == 0x2 ? 0 : op == 0x3 ? 1 : op == 0x4 ? 2 : 3;
        res = shift(c, type, a, b & 0xFF, false, &sc);
        set_nz(c, res); set_c(c, sc); c->r[rd] = res;
        return 2;
    }
    case 0x5: c->r[rd] = add_with_carry(c, a, b, carry(c), true); break;   /* ADC */
    case 0x6: c->r[rd] = add_with_carry(c, a, ~b, carry(c), true); break;  /* SBC */
    case 0x8: set_nz(c, a & b); break;                                      /* TST */
    case 0x9: c->r[rd] = add_with_carry(c, 0, ~b, 1, true); break;         /* NEG */
    case 0xA: add_with_carry(c, a, ~b, 1, true); break;                    /* CMP */
    case 0xB: add_with_carry(c, a, b, 0, true); break;                     /* CMN */
    case 0xC: res = a | b; set_nz(c, res); c->r[rd] = res; break;          /* ORR */
    case 0xD: res = a * b; set_nz(c, res); c->r[rd] = res; return 1 + mul_cycles(a); /* MUL */
    case 0xE: res = a & ~b; set_nz(c, res); c->r[rd] = res; break;         /* BIC */
    case 0xF: res = ~b; set_nz(c, res); c->r[rd] = res; break;             /* MVN */
    }
    return 1;
}

static int thumb_block(GBA *g, int rb, uint8_t list, bool load, bool push_pop, bool pc_lr) {
    /* push_pop: PUSH(STMDB SP!) / POP(LDMIA SP!), pc_lr: LR(푸시) 또는 PC(팝) 포함 */
    Cpu *c = &g->cpu;
    uint32_t full = list;
    if (pc_lr) full |= load ? (1u << 15) : (1u << 14);
    int n = __builtin_popcount(full);
    uint32_t base = c->r[rb];
    uint32_t size = n ? n * 4u : 0x40;
    if (!full) full = 1u << 15;

    bool down = push_pop && !load;
    uint32_t start = down ? base - size : base;
    uint32_t final = down ? base - size : base + size;
    uint32_t addr = start;
    bool first = true;
    for (int i = 0; i < 16; i++) {
        if (!(full & (1u << i))) continue;
        if (load) {
            uint32_t v = bus_read32(g, addr & ~3u);
            if (i == 15) write_pc(c, v & ~1u);
            else c->r[i] = v;
        } else {
            uint32_t v = c->r[i];
            if (i == 15) v += 2; /* Thumb 에서 저장되는 PC = 명령 주소 + 6 */
            if (i == rb && !first) v = final;
            bus_write32(g, addr & ~3u, v);
        }
        first = false;
        addr += 4;
    }
    if (!(load && (full & (1u << rb)))) c->r[rb] = final;
    return n + 1;
}

static int thumb_execute(GBA *g, uint16_t op) {
    Cpu *c = &g->cpu;
    uint32_t sc;

    switch (op >> 13) {
    case 0: {
        if (((op >> 11) & 3) == 3) { /* 2. ADD/SUB */
            int rd = op & 7, rs = (op >> 3) & 7;
            uint32_t v = (op & (1 << 10)) ? (op >> 6) & 7 : c->r[(op >> 6) & 7];
            c->r[rd] = (op & (1 << 9)) ? add_with_carry(c, c->r[rs], ~v, 1, true)
                                       : add_with_carry(c, c->r[rs], v, 0, true);
            return 1;
        }
        /* 1. 시프트 */
        int rd = op & 7, rs = (op >> 3) & 7;
        uint32_t res = shift(c, (op >> 11) & 3, c->r[rs], (op >> 6) & 0x1F, true, &sc);
        c->r[rd] = res; set_nz(c, res); set_c(c, sc);
        return 1;
    }
    case 1: { /* 3. 즉시값 MOV/CMP/ADD/SUB */
        int rd = (op >> 8) & 7;
        uint32_t imm = op & 0xFF;
        switch ((op >> 11) & 3) {
        case 0: c->r[rd] = imm; set_nz(c, imm); break;
        case 1: add_with_carry(c, c->r[rd], ~imm, 1, true); break;
        case 2: c->r[rd] = add_with_carry(c, c->r[rd], imm, 0, true); break;
        case 3: c->r[rd] = add_with_carry(c, c->r[rd], ~imm, 1, true); break;
        }
        return 1;
    }
    case 2: {
        if ((op >> 10) == 0x10) return thumb_alu(g, (op >> 6) & 0xF, op & 7, (op >> 3) & 7); /* 4. ALU */
        if ((op >> 10) == 0x11) { /* 5. 상위 레지스터 / BX */
            int rd = (op & 7) | ((op >> 4) & 8), rs = (op >> 3) & 0xF;
            uint32_t v = c->r[rs];
            switch ((op >> 8) & 3) {
            case 0: write_reg(c, rd, c->r[rd] + v); return rd == 15 ? 3 : 1;
            case 1: add_with_carry(c, c->r[rd], ~v, 1, true); return 1;
            case 2: write_reg(c, rd, v); return rd == 15 ? 3 : 1;
            default:
                if (v & 1) write_pc(c, v & ~1u);
                else { c->cpsr &= ~FLAG_T; write_pc(c, v & ~3u); }
                return 3;
            }
        }
        if ((op >> 11) == 0x09) { /* 6. PC 상대 로드 */
            uint32_t addr = (c->r[15] & ~3u) + (op & 0xFF) * 4;
            c->r[(op >> 8) & 7] = bus_read32(g, addr);
            return 3;
        }
        /* 7, 8. 레지스터 오프셋 로드/스토어 */
        int rd = op & 7;
        uint32_t addr = c->r[(op >> 3) & 7] + c->r[(op >> 6) & 7];
        if (!(op & (1 << 9))) {
            switch ((op >> 10) & 3) {
            case 0: bus_write32(g, addr, c->r[rd]); return 2;                   /* STR */
            case 1: bus_write8(g, addr, (uint8_t)c->r[rd]); return 2;           /* STRB */
            case 2: c->r[rd] = read32_rot(g, addr); return 3;                   /* LDR */
            default: c->r[rd] = bus_read8(g, addr); return 3;                   /* LDRB */
            }
        }
        switch ((op >> 10) & 3) {
        case 0: bus_write16(g, addr, (uint16_t)c->r[rd]); return 2;            /* STRH */
        case 1: c->r[rd] = (uint32_t)(int8_t)bus_read8(g, addr); return 3;     /* LDSB */
        case 2: c->r[rd] = ror32(bus_read16(g, addr & ~1u), (addr & 1) * 8); return 3; /* LDRH */
        default:                                                                /* LDSH */
            c->r[rd] = (addr & 1) ? (uint32_t)(int8_t)bus_read8(g, addr) : (uint32_t)(int16_t)bus_read16(g, addr);
            return 3;
        }
    }
    case 3: { /* 9. 즉시 오프셋 */
        int rd = op & 7;
        uint32_t base = c->r[(op >> 3) & 7], off = (op >> 6) & 0x1F;
        bool byte = op & (1 << 12), load = op & (1 << 11);
        uint32_t addr = base + (byte ? off : off * 4);
        if (load) c->r[rd] = byte ? bus_read8(g, addr) : read32_rot(g, addr);
        else if (byte) bus_write8(g, addr, (uint8_t)c->r[rd]);
        else bus_write32(g, addr, c->r[rd]);
        return load ? 3 : 2;
    }
    case 4: {
        if (!(op & (1 << 12))) { /* 10. 하프워드 */
            int rd = op & 7;
            uint32_t addr = c->r[(op >> 3) & 7] + ((op >> 6) & 0x1F) * 2;
            if (op & (1 << 11)) { c->r[rd] = ror32(bus_read16(g, addr & ~1u), (addr & 1) * 8); return 3; }
            bus_write16(g, addr, (uint16_t)c->r[rd]);
            return 2;
        }
        /* 11. SP 상대 */
        int rd = (op >> 8) & 7;
        uint32_t addr = c->r[13] + (op & 0xFF) * 4;
        if (op & (1 << 11)) { c->r[rd] = read32_rot(g, addr); return 3; }
        bus_write32(g, addr, c->r[rd]);
        return 2;
    }
    case 5: {
        if (!(op & (1 << 12))) { /* 12. 주소 계산 */
            uint32_t base = (op & (1 << 11)) ? c->r[13] : (c->r[15] & ~3u);
            c->r[(op >> 8) & 7] = base + (op & 0xFF) * 4;
            return 1;
        }
        if ((op >> 8) == 0xB0) { /* 13. SP 오프셋 */
            uint32_t off = (op & 0x7F) * 4;
            c->r[13] = (op & 0x80) ? c->r[13] - off : c->r[13] + off;
            return 1;
        }
        if ((op & 0x0600) == 0x0400) { /* 14. PUSH/POP */
            bool load = op & (1 << 11);
            return thumb_block(g, 13, op & 0xFF, load, true, op & (1 << 8));
        }
        break;
    }
    case 6: {
        if (!(op & (1 << 12))) /* 15. LDMIA/STMIA */
            return thumb_block(g, (op >> 8) & 7, op & 0xFF, op & (1 << 11), false, false);
        uint32_t cond = (op >> 8) & 0xF;
        if (cond == 0xF) { do_swi(g, op & 0xFF, c->cur_pc + 2); return 3; } /* 17. SWI */
        if (cond == 0xE) break;
        if (cond_pass(c, cond)) { /* 16. 조건 분기 */
            write_pc(c, c->r[15] + ((int32_t)(int8_t)(op & 0xFF) << 1));
            return 3;
        }
        return 1;
    }
    case 7: {
        switch ((op >> 11) & 3) {
        case 0: /* 18. 무조건 분기 */
            write_pc(c, c->r[15] + ((int32_t)((uint32_t)op << 21) >> 20));
            return 3;
        case 2: /* 19. BL 앞부분 */
            c->r[14] = c->r[15] + ((int32_t)((uint32_t)op << 21) >> 9);
            return 1;
        case 3: { /* 19. BL 뒷부분 */
            uint32_t next = c->cur_pc + 2;
            write_pc(c, (c->r[14] + ((op & 0x7FF) << 1)) & ~1u);
            c->r[14] = next | 1;
            return 3;
        }
        default: break;
        }
        break;
    }
    }
    enter_exception(g, MODE_UND, 0x04, c->cur_pc + 2);
    return 3;
}

/* ---- 한 명령 실행 ------------------------------------------------------ */
int cpu_step(GBA *g) {
    Cpu *c = &g->cpu;
    if (c->halted) return 4;
    bool thumb = c->cpsr & FLAG_T;
    uint32_t addr = c->r[15];
    c->cur_pc = addr;
    c->branched = false;
    int cycles;
    uint32_t size = thumb ? 2 : 4;
    if (addr < 0x4000) g->bios_latch = *(uint32_t *)&g->bios[(addr + 8) & 0x3FFC];
    /* 파이프라인: 실행 전에 이미 다음 두 명령을 가져와 둔다.
     * 그래서 바로 뒤 명령을 덮어쓰는 코드도 실제 기기처럼 옛 명령이 실행된다. */
    if (!c->pipe_valid) {
        c->pipe[0] = thumb ? bus_read16(g, addr) : bus_read32(g, addr);
        c->pipe[1] = thumb ? bus_read16(g, addr + size) : bus_read32(g, addr + size);
        c->pipe_valid = true;
    }
    uint32_t op = c->pipe[0];
    uint32_t next = c->pipe[1];
    uint32_t after = thumb ? bus_read16(g, addr + 2 * size) : bus_read32(g, addr + 2 * size);
    c->r[15] = addr + 2 * size;
    cycles = thumb ? thumb_execute(g, (uint16_t)op) : arm_execute(g, op);
    if (!c->branched) {
        c->r[15] = addr + size;
        c->pipe[0] = next;
        c->pipe[1] = after;
    }
    c->instructions++;
    /* ROM 접근 대기 시간 근사 (명령 가져오기) */
    if (addr >= 0x08000000) cycles += thumb ? 1 : 2;
    return cycles;
}
