#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""경품 이미지 정규화 (포코코드)

이전 자동 크롭은 '가장 넓은 행의 30% 미만' 행/열을 잘라내서
하얀 인형의 머리·귀·몸통과 목걸이 줄까지 잘라냈다. (예: 1탄 C상 화복 치이카와)

이 스크립트는 자르지 않는다:
  - 투명 여백만 alpha bbox 기준으로 정돈(테두리 6px 여유)
  - 정사각 420x420 캔버스에 사방 10% 안전 여백을 두고 가운데 정렬
  - 원본(assets)은 고해상 컷아웃에서 다시 만든다(깨진 3종만)
사용: python3 tools/rebuild_thumbs.py [--all-assets]
"""
import os
import sys
from PIL import Image

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WS = os.path.dirname(os.path.dirname(BASE))          # /workspace
ASSETS = os.path.join(BASE, "assets")
TH = os.path.join(ASSETS, "th")

SIZE = 420          # 썸네일 한 변
MARGIN = 0.10       # 사방 안전 여백 10%
PAD = 6             # 원본 여백 정돈 시 남기는 픽셀

Q4 = os.path.join(WS, "downloads/pokokuji-4th/cutouts")
QC = os.path.join(WS, "downloads/pokokuji-clinic/cutouts")
QE = os.path.join(WS, "downloads/pokokuji-enimai/cutouts")
QU = os.path.join(WS, "work/pokokuji-usagi/cut")
QK = os.path.join(WS, "work/pokokuji-4th/cut")

# 상품 파일명 -> 원본(고해상 컷아웃 PNG)
SRC = {}
for asset, png in [
    # ---- 1탄 교토 (ky) ----
    ("ky-01-last-geisha-usagi", "03_B_우사기_사무라이"),
    ("ky-02-a-maiko-hachiware", "02_A_하치와레_게이코상"),
    ("ky-03-b-maiko-chiikawa", "01_LAST_치이카와_마이코상"),
    ("ky-04-c-wafuku-chiikawa", "04_C_화복_치이카와"),
    ("ky-05-d-wafuku-hachiware", "05_D_화복_하치와레"),
    ("ky-06-e-wafuku-usagi", "06_E_화복_우사기"),
    ("ky-07-f-wafuku-momonga", "07_F_화복_모몽가"),
    ("ky-08-g-wafuku-shisa", "09_H_화복_시사"),
    ("ky-09-h-wafuku-furuhonya", "10_I_화복_후루혼야"),
    ("ky-10-i-wafuku-kurimanju", "08_G_화복_쿠리만쥬"),
]:
    SRC[asset] = os.path.join(Q4, png + ".png")
SRC["ky-11-j-wafuku-rakko"] = os.path.join(QK, "k_rakko.png")
# ---- 2탄 클리닉 (cl) ----
for asset, png in [
    ("cl-01-last-nurse-usagi", "03_nurse_usagi"),
    ("cl-02-a-doctor-usagi", "06_doctor_usagi"),
    ("cl-03-b-nurse-chiikawa", "01_nurse_chiikawa"),
    ("cl-04-c-nurse-hachiware", "02_nurse_hachiware"),
    ("cl-05-d-nurse-kurimanju", "05_nurse_kurimanju"),
    ("cl-06-e-nurse-momonga", "04_nurse_momonga"),
    ("cl-07-f-doctor-rakko", "11_doctor_rakko"),
    ("cl-08-g-nurse-furuhonya", "08_nurse_furuhonya"),
    ("cl-09-h-nurse-shisa", "09_nurse_shisa"),
    ("cl-10-i-nurse-anoko", "07_nurse_anoko"),
    ("cl-11-j-nurse-kabutomushi", "12_nurse_kabutomushi"),
]:
    SRC[asset] = os.path.join(QC, png + ".png")
# ---- 3탄 에니마이 (en) ----
for asset, png in [
    ("en-01-last-anoko-clock", "01_LAST_아노코_진자시계"),
    ("en-02-a-kotatsu-diorama", "02_A_코타츠_디오라마_피규어"),
    ("en-03-b-elephant-humidifier", "03_B_코끼리_가습기"),
    ("en-04-c-plush-chiikawa", "04_C_곶감_봉제인형_치이카와"),
    ("en-05-d-plush-hachiware", "05_D_곶감_봉제인형_하치와레"),
    ("en-06-e-plush-usagi", "06_E_곶감_봉제인형_우사기"),
    ("en-07-f-mascot-chiikawa", "07_F_마스코트_치이카와"),
    ("en-08-g-mascot-hachiware", "08_G_마스코트_하치와레"),
    ("en-09-h-mascot-usagi", "09_H_마스코트_우사기"),
    ("en-10-i-mascot-momonga", "10_I_마스코트_모몽가"),
    ("en-11-j-mascot-kurimanju", "11_J_마스코트_쿠리만쥬"),
    ("en-12-k-mascot-rakko", "12_K_마스코트_랏코"),
    ("en-13-l-mascot-shisa", "13_L_마스코트_시사"),
    ("en-14-m-mascot-kani", "14_M_마스코트_카니"),
    ("en-15-n-blanket", "15_N_블랭킷_2종_세트"),
    ("en-16-o-pouch-chiikawa", "16_O_파우치_치이카와"),
    ("en-17-p-pouch-hachiware", "17_P_파우치_하치와레"),
    ("en-18-q-pouch-usagi", "18_Q_파우치_우사기"),
    ("en-19-r-pouch-momonga", "19_R_파우치_모몽가"),
    ("en-20-s-pouch-kurimanju", "20_S_파우치_쿠리만쥬"),
    ("en-21-t-pouch-rakko", "21_T_파우치_랏코"),
    ("en-22-u-pouch-shisa", "22_U_파우치_시사"),
    ("en-23-v-pouch-kani", "23_V_파우치_카니"),
    ("en-24-w-canister", "24_W_캐니스터_4종_세트"),
]:
    SRC[asset] = os.path.join(QE, png + ".png")
# ---- 4탄 우사기 (us) ----
for asset, png in [
    ("us-01-last-9090-gyaru-usagi", "01_LAST_9090_gyaru"),
    ("us-02-sp1-xmas-tree", "03_B_xmas_tree"),
    ("us-03-sp2-palm-plush", "04_C_palm_plush"),
    ("us-04-sp3-baby-wrap-plush", "05_D_baby_wrap_plush"),
    ("us-05-sp4-pompompurin-usagi", "06_E_sanrio_pompompurin"),
    ("us-06-sp5-pocket-bento", "07_F_pocket_bento"),
    ("us-07-sp6-pun-keyring", "08_G_pun_keyring"),
    ("us-08-sp7-wish-star", "09_H_wish_star"),
    ("us-09-a-kiramekko-teddy", "10_I_kiramekko_teddy_xmas"),
    ("us-10-b-movie-usagi", "11_J_movie_usagi"),
    ("us-11-c-urayahabouzu", "12_K_urayahabouzu"),
    ("us-12-d-baby-star-wrap", "13_L_baby_star_wrap"),
    ("us-13-e-sukkiri-eye", "14_M_sukkiri_eye"),
    ("us-14-f-xmas-fairy", "15_N_xmas_fairy"),
    ("us-15-g-droopy-ear", "16_O_droopy_ear"),
    ("us-16-h-park-mini-keyring", "17_P_park_mini_keyring"),
]:
    SRC[asset] = os.path.join(QU, png + ".png")

# 원본을 다시 만들어야 하는 것(자동 배경 제거로 흰 몸통이 뚫린 3종)
REBUILD_ASSET = {"ky-04-c-wafuku-chiikawa", "ky-05-d-wafuku-hachiware", "ky-07-f-wafuku-momonga"}

# 표지(정사각 원본 그대로, 자르지 않음)
COVER_SRC = {
    "cl-cover": os.path.join(WS, "attachments/2026-12-13/C0735EA8-E7F2-4B61-B605-BC3B7946F471-b05f07dfd29e499b89c26aca1dca30ff.jpg"),
    "en-cover": os.path.join(WS, "attachments/2026-12-13/19128CE4-4C98-4D15-8D00-8B7ED0049C57-05b1573351b8400b811a6d86add5c14e.jpg"),
    "us-cover": os.path.join(WS, "attachments/2026-12-13/23C8B369-691B-43E9-BD0A-5DBD51969166-438a95c51f764e9f81767c2aaabad1a4.jpg"),
    "ky-cover": os.path.join(WS, "attachments/2026-12-13/26AF7DD4-7AB0-44A8-99C5-03C959C45AF0-bcb18c3128104c169005227ea7754481.jpg"),
}


def trimmed(im, thresh=8, pad=PAD):
    """투명 여백만 정돈. 내용은 절대 자르지 않는다."""
    a = im.getchannel("A").point(lambda v: 255 if v > thresh else 0)
    bb = a.getbbox()
    if not bb:
        return im
    x0, y0, x1, y1 = bb
    x0, y0 = max(0, x0 - pad), max(0, y0 - pad)
    x1, y1 = min(im.width, x1 + pad), min(im.height, y1 + pad)
    return im.crop((x0, y0, x1, y1))


def to_square(im, size=SIZE, margin=MARGIN, bg=(0, 0, 0, 0)):
    w, h = im.size
    side = max(w, h) / (1 - 2 * margin)
    s = size / side
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    im2 = im.convert("RGBA").resize((nw, nh), Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), bg)
    canvas.alpha_composite(im2, ((size - nw) // 2, (size - nh) // 2))
    return canvas


def to_asset(im, width=520, max_h=1400):
    w, h = im.size
    s = width / w
    if h * s > max_h:
        s = max_h / h
    return im.convert("RGBA").resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)


def main():
    os.makedirs(TH, exist_ok=True)
    for name in sorted(SRC):
        src = SRC[name]
        if not os.path.exists(src):
            print("!! 원본 없음", name, src)
            continue
        im = Image.open(src).convert("RGBA")
        im = trimmed(im)
        if name in REBUILD_ASSET:
            to_asset(im).save(os.path.join(ASSETS, name + ".webp"), "WEBP", quality=92, method=6)
            print("asset 재생성", name)
        alt = os.path.join(ASSETS, name + ".webp")
        base = Image.open(src if name in REBUILD_ASSET else alt).convert("RGBA")
        to_square(trimmed(base)).save(os.path.join(TH, name + ".webp"), "WEBP", quality=90, method=6)

    # 표지 교체 (정사각 그대로)
    for name, src in COVER_SRC.items():
        im = Image.open(src).convert("RGB")
        w, h = im.size
        side = min(w, h)
        im = im.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2)) if w != h else im
        im.resize((520, 520), Image.LANCZOS).save(os.path.join(ASSETS, name + ".webp"), "WEBP", quality=92, method=6)
        im.resize((SIZE, SIZE), Image.LANCZOS).save(os.path.join(TH, name + ".webp"), "WEBP", quality=90, method=6)
        print("표지 교체", name)

    # 나머지(원본 소스가 없는 것: 엔스카이 3종·구 시범판·표지)는 기존 원본에서 여백만 정돈
    for f in sorted(os.listdir(ASSETS)):
        if not f.endswith(".webp"):
            continue
        name = f[:-5]
        if name in SRC or name in COVER_SRC:
            continue
        base = Image.open(os.path.join(ASSETS, f)).convert("RGBA")
        to_square(trimmed(base)).save(os.path.join(TH, f), "WEBP", quality=90, method=6)


if __name__ == "__main__":
    main()
