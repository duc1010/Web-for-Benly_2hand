# BENLY SECONDHAND — V2
Light washed denim / vintage streetwear storefront.

## Run on Windows
Open index.html directly or use VS Code Live Server (recommended for shared browser storage). Python is optional: `python -m http.server 8000`.

- Customer: index.html
- Local demo admin: admin.html (not password-protected; do not deploy as a real admin panel).
- Seven low-resolution product thumbnails cropped from the owner's supplied Instagram screenshot are embedded in assets/catalog-preview.svg. B008 has no image because screenshot controls covered it. assets/denim-preview.svg contains a cropped denim sample. Optional higher-resolution files in assets/products/B001.webp through B007.webp and assets/denim-photo.webp override the previews if present.
- Names, sizes, prices, stock states are examples, not verified inventory. No automatic Instagram sync, backend, actual order/payment, or account login.
- V2 uses new browser storage keys to avoid stale V1 catalog data. Admin export downloads products.js; replacing the source file and clearing V2 local inventory on a test browser uses the exported dataset. Cart/favorites and admin edits are browser-local. For admin changes to appear across pages use the same localhost origin; file URLs may isolate storage.
