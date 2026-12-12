#!/usr/bin/env python3
"""한국어 표준 발음 변환기(규칙 기반, 외부 라이브러리 없음).

표기 → '소리 나는 대로' 한글. TTS 입력용.
구현 규칙: ㅎ 관련(유기음화·ㅎ탈락), 구개음화, 연음, 받침 대표음, ㄹ비음화, 비음화, 유음화, 경음화, '의' 발음.
ㄴ첨가·사이시옷 같은 단어별 현상은 EXCEPTIONS 사전으로 처리합니다.

  python3 scripts/ko_g2p.py "같이 입학을 축하해요."   →  가치 이파글 추카해요.
"""
import re
import sys

CHO = list("ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ")
JUNG = list("ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ")
JONG = [""] + list("ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ")

# 단어별 예외 (표기 → 발음). 유음화 예외, ㄴ첨가, 사이시옷 등
EXCEPTIONS = {
    "의견란": "의견난", "정신력": "정신녁", "생산량": "생산냥", "결단력": "결딴녁", "상견례": "상견녜",
    "입원료": "이붠뇨", "공권력": "공꿘녁",
    "한여름": "한녀름", "담요": "담뇨", "식용유": "시굥뉴", "색연필": "생년필", "서울역": "서울력",
    "꽃잎": "꼰닙", "깻잎": "깬닙", "솜이불": "솜니불", "맨입": "맨닙", "영업용": "영엄뇽", "알약": "알략",
    "손가락": "손까락", "술잔": "술짠", "밀가루": "밀까루", "물가": "물까", "여권": "여꿘", "초대장": "초대짱",
    "내과": "내꽈", "갈등": "갈뜽", "발전": "발쩐", "열정": "열쩡", "출장": "출짱", "글자": "글짜",
    "회의": "회이", "강의": "강이", "논의": "노니", "동의": "동이", "토의": "토이", "정의": "정이", "주의": "주이",
    "협의": "혀비", "합의": "하비", "의의": "의이", "민주주의": "민주주이", "편의": "펴니", "회의실": "회이실",
    "문법": "문뻡", "인기": "인끼", "효과": "효꽈", "잠자리": "잠자리",
}

H_ASP = {"ㄱ": "ㅋ", "ㄷ": "ㅌ", "ㅂ": "ㅍ", "ㅈ": "ㅊ"}           # 거센소리
TENSE = {"ㄱ": "ㄲ", "ㄷ": "ㄸ", "ㅂ": "ㅃ", "ㅅ": "ㅆ", "ㅈ": "ㅉ"}  # 된소리
NEUT = {"ㄲ": "ㄱ", "ㅋ": "ㄱ", "ㄳ": "ㄱ", "ㄺ": "ㄱ", "ㅅ": "ㄷ", "ㅆ": "ㄷ", "ㅈ": "ㄷ", "ㅊ": "ㄷ", "ㅌ": "ㄷ",
        "ㅎ": "ㄷ", "ㅍ": "ㅂ", "ㄿ": "ㅂ", "ㅄ": "ㅂ", "ㄵ": "ㄴ", "ㄶ": "ㄴ", "ㄻ": "ㅁ", "ㄼ": "ㄹ", "ㄽ": "ㄹ",
        "ㄾ": "ㄹ", "ㅀ": "ㄹ"}
SPLIT = {"ㄳ": ("ㄱ", "ㅆ"), "ㄵ": ("ㄴ", "ㅈ"), "ㄺ": ("ㄹ", "ㄱ"), "ㄻ": ("ㄹ", "ㅁ"), "ㄼ": ("ㄹ", "ㅂ"),
         "ㄽ": ("ㄹ", "ㅆ"), "ㄾ": ("ㄹ", "ㅌ"), "ㄿ": ("ㄹ", "ㅍ"), "ㅄ": ("ㅂ", "ㅆ"), "ㄲ": ("", "ㄲ"), "ㅆ": ("", "ㅆ")}
STEM_TENSE = {"ㄵ", "ㄻ", "ㄼ", "ㄾ"}  # 겹받침 용언 어간 뒤 경음화 (앉고→안꼬, 넓고→널꼬)


def decompose(ch):
    o = ord(ch) - 0xAC00
    if not 0 <= o < 11172:
        return None
    return [CHO[o // 588], JUNG[(o % 588) // 28], JONG[o % 28]]


def compose(c, j, k):
    return chr(0xAC00 + CHO.index(c) * 588 + JUNG.index(j) * 28 + JONG.index(k))


def g2p_word(word):
    if word in EXCEPTIONS:
        word = EXCEPTIONS[word]
    else:
        for k, v in EXCEPTIONS.items():
            if word.startswith(k):
                word = v + word[len(k):]
                break
    syl = [decompose(c) for c in word]
    if any(s is None for s in syl):  # 한글 음절만 처리 (섞여 있으면 한글 구간만)
        return re.sub(r"[가-힣]+", lambda m: g2p_word(m.group()), word) if re.search(r"[^가-힣]", word) else word
    n = len(syl)
    orig_jong = [s[2] for s in syl]
    # '의'(초성 ㅇ): 단어 끝(조사)이면 [에], 그 밖의 둘째 음절 이후는 [이] — 연음보다 먼저
    for i in range(1, n):
        if syl[i][0] == "ㅇ" and syl[i][1] == "ㅢ":
            syl[i][1] = "ㅔ" if i == n - 1 else "ㅣ"

    for i in range(n - 1):
        a, b = syl[i], syl[i + 1]
        # 1) ㅎ 받침
        if a[2] in ("ㅎ", "ㄶ", "ㅀ"):
            rest = {"ㅎ": "", "ㄶ": "ㄴ", "ㅀ": "ㄹ"}[a[2]]
            if b[0] in H_ASP:                       # 좋고→조코, 많다→만타
                b[0] = H_ASP[b[0]]; a[2] = rest
            elif b[0] == "ㅅ" and a[2] == "ㅎ":      # 좋소→조쏘
                b[0] = "ㅆ"; a[2] = ""
            elif b[0] == "ㄴ" and a[2] == "ㅎ":      # 놓는→논는
                a[2] = "ㄴ"
            elif b[0] == "ㅇ":                       # 좋아→조아, 많이→마니
                a[2] = rest
        # 2) 받침 + ㅎ → 거센소리 (축하→추카, 입학→이팍, 깨끗하다→깨끄타다)
        elif b[0] == "ㅎ" and a[2]:
            tail = a[2]
            keep, key = {"ㄺ": ("ㄹ", "ㄱ"), "ㄼ": ("ㄹ", "ㅂ"), "ㄵ": ("ㄴ", "ㅈ")}.get(tail, ("", NEUT.get(tail, tail)))
            if key in H_ASP:
                if key == "ㄷ" and b[1] == "ㅣ":    # 닫히다→다치다
                    b[0] = "ㅊ"
                else:
                    b[0] = H_ASP[key]
                a[2] = keep
    for i in range(n - 1):
        a, b = syl[i], syl[i + 1]
        # 3) 구개음화: ㄷ,ㅌ(ㄾ) + 이 → 지, 치
        if b[0] == "ㅇ" and b[1] == "ㅣ" and a[2] in ("ㄷ", "ㅌ", "ㄾ"):
            b[0] = {"ㄷ": "ㅈ", "ㅌ": "ㅊ", "ㄾ": "ㅊ"}[a[2]]
            a[2] = "ㄹ" if a[2] == "ㄾ" else ""
        # 4) 연음: 받침 + 모음 시작 음절
        elif b[0] == "ㅇ" and a[2] and a[2] != "ㅇ":
            if a[2] in SPLIT:
                a[2], b[0] = SPLIT[a[2]]
                if b[0] == "ㅆ" and a[2] in ("ㄱ", "ㅂ"):  # 없어→업써, 넋이→넉씨
                    pass
            else:
                b[0] = a[2]; a[2] = ""
    for i in range(n):
        # 5) 받침 대표음 (겹받침 ㄺ: 뒤가 ㄱ이면 ㄹ — 맑게→말께)
        k = syl[i][2]
        if k == "ㄺ" and i + 1 < n and syl[i + 1][0] == "ㄱ":
            syl[i][2] = "ㄹ"
        elif k in NEUT:
            syl[i][2] = NEUT[k]
    for i in range(n - 1):
        a, b = syl[i], syl[i + 1]
        # 6) ㄹ 비음화: ㅁ,ㅇ + ㄹ → ㄴ ; ㄱ,ㅂ + ㄹ → ㄴ (앞도 비음화)
        if b[0] == "ㄹ" and a[2] in ("ㅁ", "ㅇ", "ㄱ", "ㅂ"):
            b[0] = "ㄴ"
        # 7) 유음화: ㄹ+ㄴ, ㄴ+ㄹ → ㄹㄹ
        if a[2] == "ㄹ" and b[0] == "ㄴ":
            b[0] = "ㄹ"
        elif a[2] == "ㄴ" and b[0] == "ㄹ":
            a[2] = "ㄹ"
        # 8) 비음화: ㄱ,ㄷ,ㅂ + ㄴ,ㅁ → ㅇ,ㄴ,ㅁ
        if b[0] in ("ㄴ", "ㅁ") and a[2] in ("ㄱ", "ㄷ", "ㅂ"):
            a[2] = {"ㄱ": "ㅇ", "ㄷ": "ㄴ", "ㅂ": "ㅁ"}[a[2]]
        # 9) 경음화: ㄱ,ㄷ,ㅂ 뒤 / 겹받침 용언 어간 뒤
        if b[0] in TENSE and (a[2] in ("ㄱ", "ㄷ", "ㅂ") or orig_jong[i] in STEM_TENSE):
            b[0] = TENSE[b[0]]
    # 10) 자음 뒤 ㅢ → ㅣ (희망→히망)
    for i in range(n):
        if syl[i][1] == "ㅢ" and syl[i][0] != "ㅇ":
            syl[i][1] = "ㅣ"
    return "".join(compose(*s) for s in syl)


def g2p(text):
    return re.sub(r"[가-힣]+", lambda m: g2p_word(m.group()), text)


if __name__ == "__main__":
    print(g2p(" ".join(sys.argv[1:]) if len(sys.argv) > 1 else sys.stdin.read()))
