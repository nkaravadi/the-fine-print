# Deploy The Fine Print site

Build the page first:

```bash
python3 scripts/build_site.py
```

`site/` then holds the page with its embedded data, plus `assets/`, the
service worker, manifest, icons, and `corpus.txt.gz`.

Deploy the Worker script and the assets together with Wrangler (see
`../worker/DEPLOY.md`). An assets-only upload would leave out the Worker,
so the Ask and builder routes would not exist. Configuration values that
must stay private live only in Cloudflare, never in this repository.

Source: https://github.com/nkaravadi/the-fine-print
