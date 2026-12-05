from pathlib import Path
from PIL import Image

def prepare(root):
    root = Path(root)
    out = root / 'optimized'
    out.mkdir(exist_ok=True)
    def source(name):
        with Image.open(root / (name + '.png')) as im:
            return im.copy()
    def save(im, name, max_size, quality=88):
        im.thumbnail(max_size, Image.Resampling.LANCZOS)
        im.save(out / (name + '.webp'), 'WEBP', quality=quality, method=6)
    # Keep the full image: the yellow cap extends above the denim seam.
    save(source('hero-home'), 'hero-home', (2400, 900), 91)
    save(source('hero-shop'), 'hero-shop', (2400, 900), 91)
    im = source('hero-fitting')
    save(im.crop((round(im.width*.36), round(im.height*.16), im.width, im.height)), 'hero-fitting', (1600, 900), 91)
    im = source('denim-texture').convert('RGB')
    tile = im.crop((0, round(im.height*.10), im.width, round(im.height*.90)))
    save(tile, 'denim-texture', (2172, 800), 90)
    save(source('cream-texture'), 'cream-texture', (1254,1254), 87)
    save(source('denim-pocket').convert('RGBA'), 'denim-pocket', (800,800), 92)

if __name__ == '__main__':
    import sys
    prepare(sys.argv[1] if len(sys.argv)>1 else 'assets/design')
