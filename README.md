# London Secondary Schools

This is a list of London secondary schools ranked by their performance in the 2025 GCSE exams.  ./top-100-schools.txt is the source data.

The data was fetched from: 

curl 'https://dlv.tnl-parent-power.gcpp.io/2025?filterId=the-top-state-secondary-comprehensive-schools' \
  -H 'User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:148.0) Gecko/20100101 Firefox/148.0' \
  -H 'Accept: */*' \
  -H 'Accept-Language: en-US,en;q=0.9' \
  -H 'Accept-Encoding: gzip, deflate, br, zstd' \
  -H 'DNT: 1' \
  -H 'Sec-Fetch-Dest: empty' \
  -H 'Sec-Fetch-Mode: cors' \
  -H 'Sec-Fetch-Site: same-origin' \
  -H 'Connection: keep-alive' \
  -H 'Sec-GPC: 1' \
  -H 'If-None-Match: W/"9ddaf-RSLrZ6h8HPwSYMBvGnEjHhZ+BYc"' \
  -H 'Priority: u=0' \
  -H 'TE: trailers'

I would like to mash up the data with research on the top family neighbourhoods in London. 

As well as what properties are available near those schools:  https://github.com/scrapfly/scrapfly-scrapers/tree/main/rightmove-scraper

## Property listings

The dashboard reads Rightmove through a small Cloudflare Worker in `proxy/`, served at `london-schools-api.weishuhn.net`. It only answers requests from the GitHub Pages site and localhost.

    cd proxy && npm install
    npm test
    npm run dev      # local
    npm run deploy   # publish

## Updating the school data

    uv run python 00_fetch_data.py         # download DfE and Ofsted files to data/raw/ (590 MB, not committed)
    uv run python 07_build_all_schools.py  # write data/all_state_secondaries.json and data/private_schools.json
    uv run python 06_build_ui.py           # build the page
    uv run python -m unittest discover tests

The download script always gets the newest release. The list of schools itself comes from `data/gias_all.csv`, which is updated by hand.

Private schools are not ranked. DfE leaves out most International GCSEs, so Attainment 8 is dropped for them, and the GCSE figure is shown only where at least five GCSEs per pupil are counted. For schools without A levels, the average for all academic courses is used, which includes the IB. University destinations are left out because gap years and overseas universities count against a school. Fees are not included, because there is no official list.

`data/last_distance_offered.csv` is also kept by hand, because each council publishes last distances in its own format. It covers 13 London boroughs for September 2026 entry. New figures come out each March; each row links to its source. The `outcome` column is one of:

- `distance`: the last distance offered. Several values separated by `;` are ability bands.
- `all_offered`: everyone who applied, and was not offered a school they preferred, got a place.
- `no_cutoff`: the council lists no cut-off.
- `other`: places depend on something else, such as test scores, faith or a ballot.
