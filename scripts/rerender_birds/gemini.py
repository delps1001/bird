"""Draw one bird's sprite with Gemini, from a reference photo and a few existing sprites as style guides.

usage:
  python gemini.py photos <name> [--n 12]
      Download openly licensed iNaturalist photos: work/photos/<name>/p<i>.jpg, a numbered sheet.jpg
      and sources.txt (photo credits, for the pull request).
  python gemini.py draw <name> <photo> --style glossy_ibis,great_blue_heron [--takes 4] [--hint "..."]
      Ask Gemini for pixel art of the bird, then shrink each take to 64x64. Writes the full drawings and
      sprites to work/gemini/<name>/ and compare.png (current sprite first, then each take, 6x).
  python gemini.py shrink <name> [--takes 4] [--fit 62] [--colors 32] [--cover 0.4]
      Redo only the shrinking, with no API call.
  python gemini.py install <name> --take 2
      Write the chosen take to assets/birds/<name>.png and list it in SPECIES_LIST.txt.

<name> is the sprite's filename stem, e.g. limpkin. GEMINI_API_KEY comes from the environment or from the
git-ignored .env in the repo root.
"""
import argparse, base64, io, os, re, sys
import numpy as np
import requests
from PIL import Image, ImageDraw, ImageOps
from scipy import ndimage as ndi
from common import REPO, SPRITES, WORK

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
MODEL = "gemini-nano-banana-2.1"
KEY_COLOUR = (255, 0, 255)      # flat backdrop we ask for; no bird is this magenta

PROMPT = """Draw a {bird} ({sci}) as a retro video game sprite.
The first image is a reference photo of the species: copy its plumage pattern, colours, bill shape, neck and leg
proportions from it. The other images are existing sprites from the same set: match their pixel art style, shading,
thin dark outline and level of detail, but not their species.
Rules: true pixel art on a 64x64 grid with large, square, hard-edged pixels and no anti-aliasing. The whole bird,
bill to tail to feet, standing in side profile and facing LEFT, filling the frame. One bird only.
No ground, water, plants, shadow, text or border. The background is one flat pure magenta (#FF00FF).{hint}"""


def api_key():
    key = os.environ.get("GEMINI_API_KEY")
    env = REPO / ".env"
    if not key and env.exists():
        m = re.search(r"^\s*(?:export\s+)?GEMINI_API_KEY\s*=\s*(.+?)\s*$", env.read_text(), re.M)
        key = m and m.group(1).strip("\"'")
    return key or sys.exit(f"GEMINI_API_KEY is not set, in the environment or in {env}")


def image_part(im):
    buf = io.BytesIO(); im.save(buf, "PNG")
    return {"type": "image", "mime_type": "image/png", "data": base64.b64encode(buf.getvalue()).decode()}


def find_image(node):
    """The last image in the response, wherever the API nests it."""
    found = None
    if isinstance(node, dict):
        if node.get("data") and (node.get("type") == "image" or str(node.get("mime_type", "")).startswith("image/")):
            return node["data"]
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            found = find_image(child) or found
    return found


def generate(prompt, images, key):
    r = requests.post(URL, headers={"x-goog-api-key": key}, timeout=300, json={
        "model": MODEL, "input": [{"type": "text", "text": prompt}] + [image_part(i) for i in images],
        "response_format": {"type": "image", "aspect_ratio": "1:1", "image_size": "1K"}})
    if not r.ok:
        sys.exit(f"Gemini answered {r.status_code}: {r.text[:500]}")
    data = find_image(r.json())
    if not data:
        sys.exit(f"Gemini returned no image: {r.text[:500]}")
    return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")


def shrink(im, fit=62, colors=32, cover=0.4):
    """Key out the magenta backdrop and box-shrink to a 64x64 RGBA sprite standing on the bottom edge.
    A sprite pixel is kept when the bird covers at least `cover` of it: lower keeps thinner bills and legs."""
    rgb = np.array(im.convert("RGB")).astype(float)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    bird = np.minimum(r, b) - g < 70                          # also catches off-shade and blended magenta
    lab, k = ndi.label(bird, structure=np.ones((3, 3)))
    if not k:
        sys.exit("Nothing left after removing the background")
    sizes = ndi.sum(bird, lab, range(1, k + 1))
    bird = np.isin(lab, 1 + np.where(sizes >= sizes.max() * 0.01)[0])
    ys, xs = np.where(bird); box = np.s_[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    rgb, bird = rgb[box], bird[box].astype(float)
    h, w = bird.shape; s = fit / max(h, w); size = (max(1, round(w * s)), max(1, round(h * s)))
    small = lambda a: np.array(Image.fromarray(a.astype("float32")).resize(size, Image.BOX))
    al = small(bird)
    col = np.dstack([small(rgb[..., c] * bird) for c in range(3)]) / np.maximum(al, 1e-3)[..., None]
    mask = al >= cover
    # Quantize only the bird's own pixels, so that the backdrop doesn't use up palette entries. MAXCOVERAGE keeps
    # small accents, such as a yellow bill, that MEDIANCUT averages away.
    strip = Image.fromarray(col[mask].clip(0, 255).astype("uint8")[None], "RGB")
    out = np.zeros((size[1], size[0], 4), "uint8")
    out[mask, :3] = np.array(strip.quantize(colors, method=Image.MAXCOVERAGE, dither=Image.NONE).convert("RGB"))[0]
    out[mask, 3] = 255
    sprite = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    sprite.paste(Image.fromarray(out, "RGBA"), ((64 - size[0]) // 2, 63 - size[1]))
    return sprite


def compare(name, out, takes):
    current = SPRITES / f"{name}.png"
    if not current.exists(): current = SPRITES / "_default.png"
    cells = [("current", current)] + [(f"take {t}", out / f"s{t}.png") for t in takes]
    T = 384; sheet = Image.new("RGB", (T * len(cells), T + 16), "white")
    for i, (label, path) in enumerate(cells):
        im = Image.open(path).convert("RGBA").resize((T, T), Image.NEAREST)
        sheet.paste(im, (i * T, 16), im); ImageDraw.Draw(sheet).text((i * T + 4, 2), label, fill="black")
    sheet.save(out / "compare.png"); print("wrote", out / "compare.png")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("photos"); p.add_argument("name"); p.add_argument("--n", type=int, default=12)
    d = sub.add_parser("draw"); d.add_argument("name"); d.add_argument("photo")
    d.add_argument("--style", default="great_blue_heron,american_woodcock"); d.add_argument("--hint", default="")
    s = sub.add_parser("shrink"); s.add_argument("name")
    for q in (d, s):
        q.add_argument("--takes", type=int, default=4); q.add_argument("--fit", type=int, default=62)
        q.add_argument("--colors", type=int, default=32); q.add_argument("--cover", type=float, default=0.4)
    i = sub.add_parser("install"); i.add_argument("name"); i.add_argument("--take", type=int, required=True)
    a = ap.parse_args()

    if a.cmd == "photos":
        import fetch
        out = WORK / "photos" / a.name; out.mkdir(parents=True, exist_ok=True)
        obs = [o for o in fetch.observations(fetch.labels[a.name], a.n) if o["photos"]]
        T = 320; sheet = Image.new("RGB", (4 * T, -(-len(obs) // 4) * T), "white"); credits = []
        for n, o in enumerate(obs):
            photo = o["photos"][0]
            r = requests.get(photo["url"].replace("square", "large"), headers=fetch.HDR, timeout=30); r.raise_for_status()
            im = Image.open(io.BytesIO(r.content)).convert("RGB"); im.save(out / f"p{n}.jpg", quality=92)
            t = ImageOps.contain(im, (T, T)); sheet.paste(t, (n % 4 * T, n // 4 * T))
            ImageDraw.Draw(sheet).text((n % 4 * T + 4, n // 4 * T + 2), str(n), fill="red")
            credits.append(f"p{n}: {o['uri']} {photo.get('attribution', '')}")
        sheet.save(out / "sheet.jpg"); (out / "sources.txt").write_text("\n".join(credits) + "\n")
        print("wrote", out / "sheet.jpg"); return

    out = WORK / "gemini" / a.name; out.mkdir(parents=True, exist_ok=True)
    if a.cmd == "install":
        Image.open(out / f"s{a.take}.png").save(SPRITES / f"{a.name}.png")
        listing = SPRITES / "SPECIES_LIST.txt"; lines = listing.read_text().split("\n"); entry = f"{a.name}.png"
        if entry not in lines:
            at = next((n for n, l in enumerate(lines) if not l or l > entry), len(lines))
            lines.insert(at, entry); listing.write_text("\n".join(lines))
        print("installed", SPRITES / entry); return

    takes = range(1, a.takes + 1)
    if a.cmd == "draw":
        import fetch
        key = api_key()
        photo = Image.open(a.photo).convert("RGB"); photo.thumbnail((1024, 1024))
        styles = []
        for stem in filter(None, a.style.split(",")):
            sp = Image.open(SPRITES / f"{stem}.png").convert("RGBA").resize((768, 768), Image.NEAREST)
            bg = Image.new("RGB", sp.size, KEY_COLOUR); bg.paste(sp, (0, 0), sp); styles.append(bg)
        prompt = PROMPT.format(bird=a.name.replace("_", " ").title(), sci=fetch.labels.get(a.name, "bird"),
                               hint=" " + a.hint if a.hint else "")
        for t in takes:
            generate(prompt, [photo] + styles, key).save(out / f"full{t}.png"); print("take", t, flush=True)
    for t in takes:
        shrink(Image.open(out / f"full{t}.png"), a.fit, a.colors, a.cover).save(out / f"s{t}.png")
    compare(a.name, out, takes)


if __name__ == "__main__":
    main()
