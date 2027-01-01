/* 방송 음악: 반복곡을 부드럽게 바꿔 틀고 짧은 효과음을 얹는다. 언제 무엇을 틀지는 바깥 프로그램(show.py)이 화면 포트로 정한다.
 * 게임 자체의 소리는 내지 않는다. 파일은 Ogg Vorbis. 첫 명령이 올 때까지 소리 장치를 열지 않는다. */
#ifndef SOUND_H
#define SOUND_H

#include <stdbool.h>
#include <stddef.h>

void sound_settings(const char *path);                                  /* 크기와 음소거를 기억하는 파일. 있으면 읽는다 */
const char *sound_music(const char *path, int fade_ms, bool restart);   /* "-" = 음악 끄기. "OK" 또는 "ERR ..." */
const char *sound_effect(const char *path);
const char *sound_say(const char *path);                                /* AI 의 목소리. 말하는 동안 음악이 작아진다 */
void sound_mute(void);                                                  /* M 키 */
void sound_talk(void);                                                  /* T 키: 목소리 끄기/켜기 */
void sound_louder(int percent);                                         /* [ ] 키 */
void sound_state(char *out, size_t n);                                  /* STATE 에 넣을 json */
void sound_shutdown(void);

#endif
