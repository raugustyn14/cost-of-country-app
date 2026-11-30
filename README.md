# Canada Economic Monitor

A Streamlit dashboard that tracks Canada's economy and refreshes itself.

**Question:** Is Canada's economy slowing while inflation returns to the Bank of Canada's 2% target,
and how are the policy rate, bond yields and the exchange rate responding?

## Indicators (6 charts, 7 series)

| # | Indicator | Units | Frequency | Source (ID) |
|---|---|---|---|---|
| 1 | CPI all-items → inflation (y/y); plus CPI-trim core inflation | Index 2002=100 → % y/y; % y/y | Monthly | Statistics Canada Table 18-10-0004-01 (v41690973); Bank of Canada `CPI_TRIM` |
| 2 | Real GDP, all industries | Chained 2017 dollars, millions, seasonally adjusted → y/y % or index Feb 2020=100 | Monthly | Statistics Canada Table 36-10-0434-01 (v65201210) |
| 3 | Unemployment rate, 15+ | % of labour force, seasonally adjusted | Monthly | Statistics Canada LFS Table 14-10-0287-01 (v2062815) |
| 4 | Target for the overnight rate | % per year | Daily (steps at announcements) | Bank of Canada Valet `V39079` |
| 5 | Government of Canada 10-year benchmark yield | % per year | Daily (business days) | Bank of Canada Valet `BD.CDN.10YR.DQ.YLD` |
| 6 | Exchange rate **CAD per 1 USD** | CAD per 1 USD (rise = CAD weaker); inverse view = USD per CAD | Daily (business days) | Bank of Canada Valet `FXUSDCAD` |

All sources are primary (central bank or national statistical agency); no API keys are needed.
Every chart shows its units, frequency, source link, **latest observation date** and
**last successful refresh** time. These two dates are different things: the first is the period the newest
data point describes, the second is when the app last retrieved it without error.

## Transformations

- **Inflation:** 100 × (CPI_t / CPI_{t−12} − 1), computed from the index level (CPI is not seasonally adjusted).
- **GDP growth:** 100 × (GDP_t / GDP_{t−12} − 1); alternative view rebases the level to February 2020 = 100.
- **Exchange rate:** the Bank of Canada quotes CAD per 1 USD; the inverse is 1/x.
- **Sample:** data from 2000 are fetched; charts default to 2015 onward (adjustable in the sidebar).

## Automatic refresh and verification

1. **App cache:** `app.py` re-fetches all series when the hourly cache expires, when a page left open reruns
   (every 30 min check), or when **Refresh now** is pressed.
2. **Scheduled job:** `.github/workflows/refresh.yml` runs `python data_pipeline.py --check` every weekday
   (13:30 UTC) and commits the updated `data/` snapshot. Streamlit Cloud redeploys on each commit,
   so cold starts begin from fresh data. Trigger it manually from the *Actions* tab to test.
3. **Failure handling:** each series is refreshed independently. If one fails, its previous data and previous
   "last successful refresh" time are kept, the error is shown, and the scheduled run is marked failed.
4. **Checks built in:** Statistics Canada vectors are verified against the expected table number
   (a wrong vector ID aborts that series); the catalogue shows the series title returned by each API;
   a staleness limit per series flags data that stop updating.
5. **Offline tests:** `python -m unittest discover -s tests` checks parsing, the table check, the transformations,
   and that a failed refresh keeps old data and the old success timestamp.

To verify the refresh yourself: run `python data_pipeline.py`, open `data/meta.json` and note
`last_success_utc` and `latest_obs` for each series; run it again later (or trigger the Action) and confirm
`last_success_utc` advances while `latest_obs` changes only when the source publishes new data.

## Run locally

```bash
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python data_pipeline.py            # optional: create the first snapshot
streamlit run app.py
```

## Deploy (Streamlit Community Cloud)

1. Push the whole folder (including `.github/`, `data/`, `tests/`) to a GitHub repository.
2. At share.streamlit.io choose **New app**, branch `main`, main file `app.py`, Python 3.12.
3. In the repository's *Settings → Actions → General*, allow workflows to have **read and write** permissions.

## Limitations

- The series IDs and API formats were written from the agencies' documentation and I could not test live
  requests from the build environment (no internet). Check the **Source title (from API)** column in the
  catalogue after the first run; if a title is not what you expect, correct the ID in `SERIES` in `data_pipeline.py`.
- Statistics Canada may revise past values; the app always shows the latest vintage.
- The dashboard describes conditions; it does not forecast.
