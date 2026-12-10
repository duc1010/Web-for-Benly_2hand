# BENLY V3 — local development

Only source account: @benly_2hand. The main branch remains V2.1. This branch is a development MVP, not safe for internet exposure.

## Windows (no host Python required)
Install and start Docker Desktop. From the project root:
```powershell
powershell -ExecutionPolicy Bypass -File .\setup-v3.ps1
docker compose ps
docker compose logs web --tail 40
```
Open http://localhost:8001 and http://localhost:8001/admin. Admin password is in local .env, username is admin (the page supplies it). Never share .env. DB and Ollama are not exposed publicly. Do not publish the local service: no HTTPS, rate limiting, full media authorization, or production order hardening yet.

## Import old Instagram posts
Download JSON export for benly_2hand only. Extract ZIP(s) into imports/benly/ so media paths are relative to that directory. Do not commit export data. The importer expects posts.json or posts_1.json etc; actual Meta layouts can differ. Inspect before import:
```powershell
docker compose exec web python -m backend.import_ig /imports/benly --account benly_2hand --dry-run
docker compose exec web python -m backend.import_ig /imports/benly --account benly_2hand
```
All new posts are REVIEW (even explicit SOLD). Images and videos are copied into a Docker media volume; caption and measurements are kept. Reimport updates caption/media/inferred status but preserves reviewed values and stock. Dedup uses export ID or timestamp + media paths; different export layouts and future Graph API IDs need reconciliation. Multi-product posts need manual splitting in a later version. No real Instagram data or API token was available when writing this MVP.

## Optional Open Source AI
```powershell
docker compose --profile ai up -d ollama
docker compose exec ollama ollama pull qwen3:4b
```
Use Gợi ý AI local on an admin product. Regex is automatic, AI is advisory and does not overwrite verified values. Model downloads separately, CPU by default. No commercial AI API key.

## Tests
```powershell
docker compose exec web python -m compileall -q backend
docker compose exec web python -m unittest discover -s tests
```
The Docker image includes tests. Synthetic parser fixtures only; actual export and runtime integration require testing. Do not run docker compose down -v unless intentionally erasing persistent data.

## Orders
Public catalog lists reviewed available and sold products only. A local COD request reserves stock transactionally. Admin confirms SOLD or cancels to release. No payment, shipping integration, customer account, order expiry, production anti-abuse or Instagram writeback. Availability must be confirmed by shop; older posts are not automatically considered stock.

## Next
Verify actual JSON paths and caption examples; build official Instagram API incremental sync after access is granted; reconcile media IDs and caption edits; production auth, media authorization, order expiry, backups, hosting and HTTPS.

## V3.1 admin
Extract the Meta ZIP privately to imports/benly. In Admin > Nhập Instagram, choose the folder, confirm account and run preview, then import. This intentionally uses the local mounted folder rather than uploading a potentially huge ZIP through a browser. All imported products require review. Manual products support JPEG/PNG/WebP upload (10 MB each, resized WebP), bulk status changes skip reservations and invalid records. AI is disabled by default; enable only if Ollama is installed. Customer list is derived from local orders, and confirmed order value is not collected revenue. Auto sync is not yet connected.
For full backup, run in PowerShell from project root:
```powershell
docker compose exec -T db pg_dump -U benly -d benly -Fc -f /tmp/benly.dump
docker compose cp db:/tmp/benly.dump .\benly.dump
docker compose exec -T db rm /tmp/benly.dump
```
Also back up media volume and private imports separately. Admin JSON snapshot excludes media bytes and is not a complete restore package. Keep snapshots private.

## V3.2 — official Instagram Login (read only)
Create a Meta app at https://developers.facebook.com/apps/ and configure Instagram API with Instagram Login, for the professional account benly_2hand. Request instagram_business_basic, add/authorize the account in the app dashboard and generate a User Access Token. Never paste the token in chat, screenshots or GitHub. Add IG_ACCESS_TOKEN to private .env, set IG_API_VERSION to a supported version shown in Meta (default v25.0), then run docker compose up -d --build db web. In Admin > Settings check identity, run manual sync, and enable automatic sync if successful. Auto sync runs every 30 minutes by default while the local backend is running. Renew long-lived token manually before expiry. 
Reads posts within a rolling 30-day window (max 20 pages of 50, older archives via ZIP). New posts require review. Existing available products with a standalone SOLD marker become SOLD; changed captions otherwise go back to review, reservations/hidden/sold are preserved. Reserved SOLD conflicts are reported. Cross-source dedup is only exact unique timestamp + caption; changed or ambiguous matches require manual review. Media is downloaded from approved Meta CDN domains with size caps; partial downloads can require manual correction. Not a historical full sync, webhook, comment/DM reader, publication API, auto token refresh or production deployment. Existing old posts outside the window are not reconciled automatically. No live token was available for verification.

### Unified Login compatibility update (V3.2.1)
For new Meta apps using Unified Login, use IG_LOGIN_MODE=unified (default), IG_API_VERSION=v27.0 or an explicitly supported version, and a valid authorized token with instagram_basic. The backend uses graph.facebook.com and discovers the assigned Instagram account via /me/assigned_instagram_accounts, verifying its username via the account endpoint. If asset discovery is unavailable, set IG_ACCOUNT_ID to the actual Instagram account ID (not the app/configuration ID); the account endpoint must still verify benly_2hand. Older Instagram Login remains opt-in with IG_LOGIN_MODE=instagram. Never disclose tokens; revoke exposed tokens and generate replacements. No live credentials were used to validate this update.

### BENLY caption format (V3.3 parser)
Labelled bare prices 10–999 are interpreted as thousands of VND, ranges kept as strings (e.g. 84–90), cạp trước/sau parsed, condition text captured. Material remains in original caption and parser output, not a separate persisted column. Missing SOLD does not mean available. To upgrade already imported review records: docker compose exec web python -m backend.reparse (preview), then add --apply. Only fields still equal to the legacy parser output are changed. No stock status changes. Test with real caption variants before bulk approval.

## V3.4
Admin > Cài đặt: kiểm tra kết nối, đồng bộ 30 ngày, đồng bộ lịch sử tối đa 100 trang x 50 bài (Meta may return fewer), progress and run logs. History uses synchronous local request with progress polling; do not shut down Docker during the run. A disk guard stops before the next post if Docker filesystem free space is below 8 GiB. Retry deduplicates Graph IDs and reuses known media signatures. Never assume the API exposes every historic post. Existing review records: run backend.reparse --apply to fill material; preview classification then apply explicitly in Admin. New graph posts with clear SOLD and price/name can be archived automatically. Auto-publish available is off by default; opt-in only if shop always marks sold items, applies to recent complete data; history unknown remains review. Reserved, hidden, sold and manually approved records are not bulk reclassified. No model required.

History runs also stop before the next post after approximately 3 GiB of growth in the Docker filesystem per run. The filesystem free space can differ from the Windows host volume; verify D: free space before and between runs. Restart recovers interrupted sync logs; Graph IDs are reused on retry. The batch cap is not a guarantee on physical VHDX growth.

## V3.5 caption audit (first stage)
Set OLLAMA_MODEL=qwen3.5:2b-q4_K_M in .env and keep the existing local GPU Compose configuration. Caption audit uses structured JSON, think=false, context 2048, output cap 512. AI quotes the complete original price line; deterministic parser converts to VND. Differences are review signals, not proof of accuracy. Admin product AI button stores the comparison only; CLI `docker compose exec web python -m backend.audit_ai --limit 10` previews ten uncached captions; add --save to persist suggestions (never stock or product fields). No automatic AI in the sync scheduler. Vision and ground-truth evaluation are not implemented yet.

### V3.5.1 caption audit v2
Flat Vietnamese-key schema, two synthetic few-shot examples, one waist value/type, raw price token with source validation, known boilerplate reduction. Run `docker compose exec web python -m backend.audit_ai --limit 10 --previous-v1 --save` to retest the same prior v1 records, preserve old results, report raw disagreements. These are agreement tests, not independent AI accuracy. No automatic product or inventory writes. Vision remains unimplemented.

### V3.5.2 caption audit v3
Separate recognized measurement labels onto individual lines for AI input, with original caption retained for validation. Add scalar-waist and Cargo Jeans examples and explicit category precedence. Retest unchanged previous v2 captions: `docker compose exec web python -m backend.audit_ai --limit 10 --previous-v2 --save`. Preserve both prior versions when available. For previously unaudited captions use `--fresh` (not with previous flags). No fallback overwrites model outputs to inflate agreement. Regression tests validate comparison, not live model accuracy. No stock or product facts are changed.

### V3.5.3 explicit caption facts
Product names are merchant-defined; name and category are excluded from AI schema and scoring. Existing product names and categories are unchanged; legacy categories are not image-verified. Retest old v3 with `--previous-v3` or use `--fresh` for new products. Prior audit versions remain available. Scope is narrower; do not compare full v3 and facts-only v4 rates as model improvements. Experimental visual preview is read-only; see `python -m backend.vision_preview --help`.

### V3.6 preview: color and artwork only
The read-only visual preview (`visual-color-art-v2`) returns exactly `color`, `printed_graphic`, and `embroidered_graphic`. Each artwork field is present/not_visible/unknown; not_visible is limited to the selected image. No visual form, pattern, pockets, carpenter, wash or material classification. Merchant names, existing descriptions/material, legacy categories and caption facts are unchanged. Run `docker compose exec web python -m backend.vision_preview --limit 3` to retest. No automatic database writes or storefront filtering; human validation is still needed.

### V3.6.1 preview: Color + Graphic
Supersedes the three-field visual preview. `visual-color-graphic-v3` returns exactly `color` and `graphic`. Graphic includes visible printed or embroidered decorative artwork/lettering, without distinguishing the technique. Values: present, not_visible, unknown. The latter two are image-level observations, not verified whole-product absence. No database changes, and no storefront filters yet. Retest with `docker compose exec web python -m backend.vision_preview --limit 10`.

### V3.6.2 Color + Graphic multi-image
Analyze up to three distinct local images sequentially. Color is the plurality of known colors (ties unknown); any positive graphic observation yields present, otherwise unknown at product level. `docker compose exec web python -m backend.vision_preview --limit 10 --max-images 3 --save` persists only cached suggestions. Admin detail has AI preview, use suggestion, manual review and explicit confirmation. Plain requires human confirmation. Storefront filters use only verified attributes for current media hash. No product facts or stock updates. Existing categories and material are unchanged. No automatic sync-time AI.

### V3.7 storefront-first
Remove decorative demo hero and old title-based category tabs from storefront; put brand story under About. Vietnamese retail interface, color swatches, graphic buttons, measurement filters (waist, length, opening, thigh), reset controls. Only previously approved products appear; no stock changes or automatic publication. Keep technical messages in admin, not customer pages. Existing product titles remain merchant-defined.

### V3.8 storefront redesign
Separate hash-routed home, shop, available, sold, fitting, about, policy and contact views with shared denim/cream sidebar and header. Home and banners use real public product images only; no demo products or invented prices. Filters: price, verified color, verified graphic and measurement ranges. Fitting room uses local browser image preview and selected available product for side-by-side comparison only; virtual try-on generation is not connected. No customer image upload or body-size inference. Existing order endpoint and admin remain intact. No inventory publication, database migration or AI model changes.

### V3.8.1 storefront visual correction
Home and shop hero images are now fixed local WebP files, cropped from the user-provided design references. They are editorial illustration, not product inventory, and remain visible with an empty catalog. No embedded reference text or demo prices. Vietnamese text normalized to NFC; system font stacks support Vietnamese; larger slogan, sticky header, and clipped sidebar decoration. No database, model, or inventory changes. Review illustration image usage rights before public commercial deployment.

V3.8.1 visual follow-up: use full-size AVIF crops (635×266 and 865×248), with WebP fallback; retained source crop aspect ratios and no embedded lettering. Verify asset hashes, HTML references, JavaScript syntax and responsive layout in an isolated browser fixture. Full Docker/browser integration still requires local smoke testing.

### V3.8.2 — original design assets
Use the original PNG files in `assets/design/`; Docker generates optimized WebP files using Pillow at build time (`scripts/prepare_design.py`). Home and shop use full-resolution editorial images, and fitting uses a crop excluding embedded header and text. Repeating denim texture preserves the original weave direction without mirroring; cream texture and transparent pocket use original artwork. No upscaling. The pocket is hidden on short/mobile viewports to avoid covering navigation. The standalone reference and accidentally saved browser folder are excluded from Docker; no existing user files are deleted. No Compose, database, AI or order changes. For a non-Docker static preview, run `python scripts/prepare_design.py assets/design` first (Pillow required). Run `docker compose --profile ai up -d --build db web ollama` to refresh the storefront.

### V3.9 catalog alignment
Admin product filters use confirmed color/graphic rather than title-derived category. Table displays garment measurements and confirmed visual attributes. Legacy category/material fields are preserved but hidden from editing. `python -m backend.catalog_review` previews; `--apply-sold` explicitly publishes only Instagram review products with matching explicit SOLD caption evidence, positive price, name and existing local image. Unknown stock stays in review; use manual bulk confirmation only after physical inventory verification. Public catalog excludes products without readable local paths and home can show clearly labeled sold archive if no available items. AI audit/vision suggestions remain separate and require confirmation. No database schema or Compose changes.

### V3.9.1 merchant-confirmed stock rule
BENLY confirms no SOLD means available. Run `python -m backend.catalog_review` for preview and `python -m backend.catalog_review --apply-available --apply-sold` to publish eligible review items and enable ig_auto_publish. Requires positive price, local image and waist/length/opening/thigh for available; ambiguous SOLD markers remain in review. Explicit SOLD wins; protected statuses are not reopened. Auto publishing applies to live Graph sync, including history fetched from Graph. No AI classification or database schema changes.

### V3.9.2 legacy captions
Parser recognizes decorated SOLD suffix on title, labelled Zá shorthand and Eo chun ranges. Catalog preview re-parses stored review captions without writes; publishing writes only missing price/name/measurements and explicit SOLD evidence for eligible rows, never overwrites existing facts or protected stock. Ambiguous captions and missing garment measurements remain in review. No media downloads or AI inference required.

### V3.9.3 legacy archive and hold markers
Explicit decorated SOLD in the first two nonempty heading lines supports suffix annotations, SSOLD, and SOLD Threads. For a SOLD item with explicit blank price field and a recorded length, preserve null price; the storefront says Không lưu giá. Pending, deposited and temporarily unavailable captions stay out of sale; existing reserved/hidden/sold states are protected. Pants with known waist, length and opening may be available without thigh measurement. No fabricated values. Non-product/upper-body entries still require merchant review. Public sold titles strip status and trailing annotations. No schema changes.

### V3.9.4 BENLY stock policy
Merchant explicitly requests PENDING, Peding, PENDING L, tạm hết and đã cọc markers to count as SOLD in the catalog. Parser, sync and catalog review use this mapping. Review also catches existing available Instagram items bearing these markers. Reserved, hidden and sold rows remain protected; no order or revenue changes. Archive eligibility still applies to review rows, and no prices are invented. Original captions are preserved. SOLD remains sticky; removing a marker does not automatically reopen an item.

### V3.9.5 upper garment measurements
Recognize explicitly labelled Ngang/Ngang áo as width_cm, separate from Ngang eo. Upper profile requires width and length and no pants-specific measurements; pants continue to require waist, length and opening. Name and category are not used to infer profile. Catalog preview fills missing width for review rows and applies only on publication. Existing confirmed values and protected stock stay unchanged. Admin and storefront display Ngang áo; storefront adds width range filter. The optional AI audit remains unchanged in this patch.

### V3.9.6 AI audit v5 and visual preview v5
Text audit adds Ngang/Ngang áo (width_cm), Zá prices, blank prices, Eo chun and updated SOLD/PENDING policy. Raw model output remains separate from Regex; agreement is not accuracy. Vision prompt now covers upper garments as well as pants, still only color and printed/embroidered artwork, never assumes plain from missing evidence. Both CLIs support --status available (or sold/review/all) and --limit up to 100. Run `python -m backend.audit_ai --status available --limit 50 --save` and `python -m backend.vision_preview --status available --limit 50 --max-images 3 --save`. Only suggestions are saved; no inventory or verified visual fields change. New versions invalidate old suggestions for cache reuse, preserve text audit history; verified visual fields remain intact.

### V3.9.7 simplified color filters
Public and admin catalog filters offer black, blue/green (Xanh), white, camo and other. Unknown remains distinct and is selectable in admin; unverified products appear under All but not Other. Detailed previously verified colors are retained and grouped at read time; admin editor retains legacy options and adds camo. Vision v6 uses only black, blue, green, white, camo, other and unknown, with explicit visual camouflage evidence. Old suggestions are not automatically confirmed or converted to camo. Graphic rules are unchanged. No database migration or inventory writes.

### V3.9.8 working catalog filters
Public/admin filters use verified visual facts first, otherwise fresh current-version AI suggestions marked provisional. No verified fields are written. Provisional plain requires all media to be photos, at least two distinct photos, full coverage, no skipped images and all observations not_visible. Unknown is never treated as plain. Storefront adds Áo/Quần by explicit measurement profile (not title), hides incompatible measurement inputs and clears those values when switching. Có họa tiết/Tối giản toggle off when clicked again; reset clears all filters. Camouflage alone is not graphic. AI Text and Vision inference prompts unchanged in this patch.

### V3.9.9 legacy sold shirts in storefront
Previously published Instagram/export items may lack width_cm because catalog review protects sold rows. Public catalog now projects missing width/length from explicit unambiguous Ngang and Dài labels, only for upper measurement profiles without pants evidence, preserving stored values and stock. The existing Áo filter uses the recovered width. No database writes, no AI rerun, no reimport. Hidden/review/reserved and missing-media items remain excluded. Upper garments without explicit recoverable measurements require manual review.

### V3.9.10 cargo pocket filter
Phong cách now includes independent Túi hộp toggle alongside Có họa tiết and Tối giản. Vision v7 uses a separate cargo-only inference per image; existing fresh v6 image color/graphic results can be reused on CLI runs. Legacy v6 color/graphic suggestions stay usable until refreshed. Cargo requires visible outer-leg utility pockets, not ordinary pockets or upper-garment pockets. Only positive evidence is provisional; absence requires merchant confirmation. Admin supports cargo filtering and confirmation. No stock or price changes and no DB schema migration.

### V3.9.11 Vision V8
Separate color, graphic and cargo inference. Cargo looks for extra large pockets anywhere on the legs, including flat sewn-on denim pockets; 768px default, 512/1024 selectable with increased context, no artificial upscaling. Fresh V6/V7 colors remain reusable and visible. `--cargo-only` reuses existing per-image color/graphic, rechecks cargo and preserves prior image set; full mode refreshes legacy graphic independently. `--fresh` forces cargo re-inference. Example read-only benchmark: `python -m backend.vision_preview --status available --limit 50 --cargo-only --cargo-size 768`; add `--save` after checking. No stock, price, measurements or verified fields changed. No model or schema migration. Accuracy must be tested on real images; larger sizes may require more memory.

### V3.9.11 pause experimental cargo
Merchant postponed cargo filtering. Storefront and admin controls hide cargo; default vision inference (CLI and admin) only runs Color and Graphic. Existing compatible cached cargo observations and manually verified fields are retained, and are not used by the storefront UI. The experimental `--cargo-only` path remains available for future testing. Cache completion for normal runs depends on the split Graphic task, not cargo. No inventory, price or measurement changes.

### V3.9.12 visual filters only for in-stock storefront
Color and style filters appear only on #available. Leaving the page clears those selections, and archived and general catalog routes ignore them independently of UI state. Price, measurements, search, sort and garment type remain available. Admin and saved AI data are unchanged. No new AI processing needed for sold products.
