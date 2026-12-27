# Teaching website

This folder builds the website for the materials in this repository using
[Quarto](https://quarto.org). The notebooks and PDFs stay where they are in the repo.
The site reads them and never modifies them, and notebooks are **never executed**: the
site shows the outputs saved in each notebook.

## Add or change something

Everything about an item (title, description, topic, Qiskit badge, known issues, pairings,
where it was taught) lives in **`catalog.yml`**. To add a new notebook or PDF:

1. Commit the file anywhere in the repo.
2. Add an entry under `items:` in `catalog.yml`. The comments at the top list the fields.
3. Push. The GitHub Action rebuilds and publishes the site.

`build.py` stops with a clear message if an entry points at a missing file or unknown topic.
It also lists notebooks and PDFs in the repo that are not yet in the catalog.

Hand-written pages you can edit directly: `index.qmd` (home), `setup.qmd`, `_quarto.yml`
(navigation, footer) and `styles/`. Everything else is generated, so don't edit it:
`notebooks/`, `notes/`, `topics/`, `materials.qmd`, `courses.qmd`, `_gen/`, `files/`, `assets/gen/`.

## Build locally

Needs Python with `pyyaml` and `pillow`, Ghostscript (`brew install ghostscript`) and the
[Quarto CLI](https://quarto.org/docs/get-started/).

```bash
python site/build.py      # generate pages, page images and thumbnails
quarto preview site       # live preview at http://localhost:4200
# or: quarto render site  # static output in site/_site
```

## Publish

`.github/workflows/publish-site.yml` builds and deploys on every push to `main`. One-time
setup: **Settings → Pages → Build and deployment → Source: GitHub Actions**. The site
will be at `https://ritajitmajumdar1.github.io/Teaching/`. If you rename the repository,
update `site-url` in `_quarto.yml` and `github_repo` in `catalog.yml`.
