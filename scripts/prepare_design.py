from pathlib import Path
from PIL import Image, ImageOps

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
    im = source('hero-home')
    save(im.crop((0, round(im.height*.045), im.width, im.height)), 'hero-home', (2400, 900), 91)
    save(source('hero-shop'), 'hero-shop', (2400, 900), 91)
    im = source('hero-fitting')
    save(im.crop((round(im.width*.36), round(im.height*.16), im.width, im.height)), 'hero-fitting', (1600, 900), 91)
    im = source('denim-texture').convert('RGB')
    side = round(im.height*.70)
    tile = im.crop(((im.width-side)//2, (im.height-side)//2, (im.width-side)//2+side, (im.height-side)//2+side))
    tiled = Image.new('RGB', (side*2, side*2))
    tiled.paste(tile,(0,0)); tiled.paste(ImageOps.mirror(tile),(side,0))
    tiled.paste(ImageOps.flip(tile),(0,side)); tiled.paste(ImageOps.flip(ImageOps.mirror(tile)),(side,side))
    save(tiled, 'denim-texture', (1200,1200), 90)
    save(source('cream-texture'), 'cream-texture', (1254,1254), 87)
    save(source('denim-pocket').convert('RGBA'), 'denim-pocket', (800,800), 92)

if __name__ == '__main__':
    import sys
    prepare(sys.argv[1] if len(sys.argv)>1 else 'assets/design')
