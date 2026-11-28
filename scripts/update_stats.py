"""Refresh self-contained profile cards from public GitHub data. Python 3.10+."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from html import escape
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

BASE = Path(__file__).resolve().parents[1]
BG, LINE, WHITE, MUTED, CYAN, PINK = '#080D12', '#223741', '#EAF3F5', '#9EB2BA', '#45DFE5', '#FF80AD'


def fetch(url: str):
    headers = {'User-Agent': 'Kawthar-Profile-Stats', 'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'}
    token = os.environ.get('GH_TOKEN')
    if token:
        headers['Authorization'] = 'Bearer ' + token
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as response:
        return json.load(response)


def collect(user: str, cached: Path | None = None) -> dict:
    if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?', user):
        raise ValueError('Invalid GitHub username.')
    if cached:
        profile = json.loads((cached / 'github-user.json').read_text(encoding='utf-8-sig'))
        repos = json.loads((cached / 'github-repos.json').read_text(encoding='utf-8-sig'))
    else:
        profile = fetch(f'https://api.github.com/users/{urllib.parse.quote(user)}')
        repos = []
        for page in range(1, 101):
            batch = fetch(f'https://api.github.com/users/{urllib.parse.quote(user)}/repos?type=owner&per_page=100&page={page}')
            if not isinstance(batch, list):
                raise ValueError('Unexpected repository response.')
            repos.extend(batch)
            if len(batch) < 100:
                break
        else:
            raise ValueError('Repository pagination exceeded the supported limit.')
    if profile.get('login', '').lower() != user.lower():
        raise ValueError('The public profile does not match the requested account.')
    public = [r for r in repos if not r.get('private', False) and r.get('owner', {}).get('login', '').lower() == user.lower()]
    # Repository totals include owned forks. These are not contribution totals.
    if len(public) != profile['public_repos']:
        raise ValueError('Incomplete or changing repository snapshot; existing cards were preserved. Try again later.')
    return {
        'user': profile['login'], 'public_repos': len(public),
        'stars': sum(r['stargazers_count'] for r in public),
        'forks': sum(r['forks_count'] for r in public),
        'followers': profile['followers'],
        'date': datetime.now(timezone.utc).date().isoformat(),
    }


def text(x,y,value,size=18,color=WHITE,weight=400):
    return f'<text x="{x}" y="{y}" fill="{color}" font-family="Segoe UI, Arial, sans-serif" font-size="{size}" font-weight="{weight}" text-anchor="middle">{escape(str(value))}</text>'


def render(data: dict, mobile: bool = False) -> str:
    w,h=(600,370) if mobile else (1000,234)
    body=f'<rect x="1" y="1" width="{w-2}" height="{h-2}" rx="20" fill="{BG}" stroke="{LINE}"/>'
    body+=text(w/2,36,'PUBLIC SIGNAL / @'+data['user'],20 if mobile else 15,MUTED)
    values=[('PUBLIC REPOS',data['public_repos'],CYAN),('REPO STARS',data['stars'],PINK),('FORKS RECEIVED',data['forks'],CYAN),('FOLLOWERS',data['followers'],PINK)]
    for i,(label,n,color) in enumerate(values):
        col,row=(i%2,i//2) if mobile else (i,0)
        x=(col+.5)*(w/(2 if mobile else 4))
        y=111+row*116 if mobile else 119
        body+=text(x,y,format(n,','),46 if mobile else 48,color,600)
        body+=text(x,y+31,label,20 if mobile else 13,WHITE,500)
    if mobile:
        body+=f'<path d="M300 65V278M60 172H540" fill="none" stroke="{LINE}"/>'
        body+=text(w/2,316,'PUBLIC SNAPSHOT / '+data['date']+' UTC',16,MUTED)
        body+=text(w/2,344,'Public owned repositories, including forks',16,MUTED)
    else:
        body+=f'<path d="M250 73V166M500 73V166M750 73V166M35 185H965" fill="none" stroke="{LINE}"/>'
        body+=text(w/2,214,'PUBLIC SNAPSHOT / '+data['date']+' UTC · Public owned repositories, including forks',12,MUTED)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-labelledby="title desc">
<title id="title">{escape(data['user'])} — public GitHub snapshot</title><desc id="desc">{data['public_repos']} public repositories; {data['stars']} repository stars and {data['forks']} forks received; {data['followers']} followers. Repository totals cover public owned repositories, including forks. Fetched {data['date']} UTC. Not a count of private activity or total contributions.</desc>{body}</svg>'''


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--user',default='ikramikram2020')
    parser.add_argument('--from-cache',type=Path,help=argparse.SUPPRESS)
    args=parser.parse_args()
    data=collect(args.user,args.from_cache)
    assets=BASE/'assets'
    if not assets.is_dir():
        raise ValueError('Run this script from the supplied profile kit; assets/ is missing.')
    # Complete collection, rendering and XML parsing before touching either file.
    cards={'stats.svg':render(data),'stats-mobile.svg':render(data,True)}
    for value in cards.values():
        ET.fromstring(value)
    for filename,value in cards.items():
        staged=assets/(filename+'.tmp')
        staged.write_text(value,encoding='utf-8')
        staged.replace(assets/filename)
    print('Updated public stats:',json.dumps(data,sort_keys=True))


if __name__=='__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError) as error:
        print(f'Stats update failed; existing cards were preserved. {type(error).__name__}: {error}',file=sys.stderr)
        sys.exit(1)
