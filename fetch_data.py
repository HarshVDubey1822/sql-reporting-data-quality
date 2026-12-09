"""Download the public dataset used by this project.

Dataset: NYC 311 Service Requests, all requests created in September 2026.
Source : https://data.cityofnewyork.us/resource/erm2-nwe9 (Socrata dataset id erm2-nwe9)
Licence: NYC Open Data, published by the City of New York for public use.

The extract fixes the columns and the month so the numbers are repeatable. The
API is live, so a fresh pull can differ: records are edited and closed after the
fact. The CSV this project was built on is committed? No - see data/README.md.
"""
import hashlib
import pathlib
import urllib.parse
import urllib.request

BASE = "https://data.cityofnewyork.us/resource/erm2-nwe9.csv"
COLUMNS = ["unique_key", "created_date", "closed_date", "agency", "complaint_type", "descriptor",
           "borough", "status", "latitude", "longitude", "incident_zip"]
WHERE = "created_date >= '2026-09-01T00:00:00' AND created_date < '2026-10-01T00:00:00'"
DEST = pathlib.Path(__file__).resolve().parent / "data" / "nyc311_sep2026.csv"


def main():
    DEST.parent.mkdir(parents=True, exist_ok=True)
    if not DEST.exists():
        params = {"$select": ",".join(COLUMNS), "$where": WHERE, "$limit": "400000", "$order": "unique_key"}
        url = BASE + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
        print("downloading", url)
        urllib.request.urlretrieve(url, DEST)
    raw = DEST.read_bytes()
    print("file  :", DEST)
    print("bytes :", len(raw))
    print("sha256:", hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
