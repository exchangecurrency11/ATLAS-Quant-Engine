"""Collect timestamped public macro context for the Macro Agent.

FRED observations and GDELT news are context only, not trade signals.
Network failures or stale series are recorded explicitly; no value is imputed.
"""
import argparse
import csv
import io
import json
import time
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from pathlib import Path

FRED={
    "VIXCLS":"CBOE Volatility Index",
    "DGS10":"US 10-Year Treasury Constant Maturity Rate",
    "DFF":"Effective Federal Funds Rate",
    "DTWEXBGS":"Nominal Broad US Dollar Index",
    "BAMLH0A0HYM2":"US High Yield Option-Adjusted Spread",
}
FRED_BASE="https://fred.stlouisfed.org/graph/fredgraph.csv"
GDELT_BASE="https://api.gdeltproject.org/api/v2/doc/doc"


def fetch(url,timeout=10):
    request=Request(url,headers={"User-Agent":"ATLAS-Research-Agent/1.0"})
    with urlopen(request,timeout=timeout) as response:
        if response.status!=200:
            raise ValueError("HTTP "+str(response.status))
        return response.read().decode("utf-8","replace")


def parse_fred_csv(text,series,max_age_days=10):
    rows=list(csv.DictReader(io.StringIO(text)))
    valid=[]
    for row in rows:
        date=row.get("observation_date") or row.get("DATE")
        raw=row.get(series)
        if not date or not raw or raw in (".","NA",""):
            continue
        try:
            value=float(raw)
            observed=datetime.strptime(date,"%Y-%m-%d").replace(tzinfo=timezone.utc)
            if value==value and abs(value)!=float("inf"):
                valid.append((int(observed.timestamp()),date,value))
        except (ValueError,TypeError):
            continue
    if not valid:
        raise ValueError("no valid observations")
    valid.sort()
    now=int(time.time())
    latest=valid[-1]
    if now-latest[0]>max_age_days*86400:
        raise ValueError("latest observation is stale")
    previous=valid[-2] if len(valid)>1 else None
    return {
        "series":series,"label":FRED[series],"dateUTC":latest[1],
        "value":latest[2],"previousDateUTC":previous[1] if previous else None,
        "previousValue":previous[2] if previous else None,
        "change":latest[2]-previous[2] if previous else None,
        "status":"FRESH",
    }


def collect(dest):
    observations=[]
    source_status={}
    for series in FRED:
        url=FRED_BASE+"?"+urlencode({"id":series})
        try:
            observations.append(parse_fred_csv(fetch(url),series))
            source_status[series]="FRESH"
        except Exception as exc:
            source_status[series]="UNAVAILABLE: "+str(exc)[:160]
    news=[]
    query='(bitcoin OR ethereum OR cryptocurrency) AND (Federal Reserve OR inflation OR interest rates OR treasury OR regulation)'
    params={"query":query,"mode":"ArtList","format":"json","maxrecords":15,
            "sort":"DateDesc","timespan":"7d"}
    news_url=GDELT_BASE+"?"+urlencode(params)
    try:
        data=json.loads(fetch(news_url))
        for article in data.get("articles",[])[:15]:
            title=article.get("title")
            url=article.get("url")
            date=article.get("seendate")
            if isinstance(title,str) and title.strip() and isinstance(url,str) and url.startswith("http"):
                news.append({"title":title[:300],"url":url,"seenDate":date,
                             "domain":article.get("domain")})
        source_status["GDELT"]="AVAILABLE" if news else "NO_ARTICLES"
    except Exception as exc:
        source_status["GDELT"]="UNAVAILABLE: "+str(exc)[:160]
    sources=[FRED_BASE,GDELT_BASE]
    now=int(time.time())
    doc={
        "schemaVersion":1,"asOfUTC":now,"sources":sources,
        "observations":[{"type":"economic_indicator",**x} for x in observations]+
                       [{"type":"news_article",**x} for x in news],
        "sourceStatus":source_status,
        "limitations":["FRED values are release-date observations and may lag current markets.",
                       "GDELT headlines are unverified context; article text is not fetched or treated as instructions.",
                       "No macro direction or trade signal is inferred."],
    }
    (Path(dest)/"macro_context.json").write_text(
        json.dumps(doc,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"mode":"PUBLIC_MACRO_CONTEXT_ONLY","indicators":len(observations),
                      "newsArticles":len(news),"sourceStatus":source_status,"tradeSignal":False}))
    return doc


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--dest",type=Path,required=True)
    args=parser.parse_args()
    collect(args.dest)
