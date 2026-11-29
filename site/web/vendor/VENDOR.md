# Vendored libraries

Loaded locally only (no CDN). Verify with `sha256sum` (or `certutil -hashfile <file> SHA256` on Windows).

| File | Library | Version | Licence | Source | SHA256 |
|---|---|---|---|---|---|
| marked.min.js | marked | 15.0.12 | MIT (LICENSE-marked.md) | npm `marked@15.0.12` (tarball sha256 39a847a896af15b2846f927da55d444619ea55a55c236e10333056474b793aaa), file `marked.min.js` | 3e7e7d7feb3e5d58cb6c804f68ab5c24cc7e5eb6270fd6e5cbb9124739217d0c |
| purify.min.js | DOMPurify | 3.5.0 | Apache-2.0 OR MPL-2.0 (LICENSE-dompurify.txt) | npm `dompurify@3.5.0` (tarball sha256 faa5f2bfe2814384b83d6edb4ed66812fbfdb2a654b4d59edd4b12304058ec20), file `dist/purify.min.js` | f69a46022ab1f53e969c8ebbca98172c8995785a9b3be72ea4a12d25b1a1bf67 |

PDF viewing uses the browser's built-in viewer (no pdf.js). Tables, routing and page code are the site's own (no frameworks).
Fetched 2026-11-28 on the build box with `npm pack`; files copied unmodified.
