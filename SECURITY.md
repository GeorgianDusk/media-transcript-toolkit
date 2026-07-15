# Security Policy

## Sensitive local files

Never commit or share:

- browser-exported `cookies.txt`
- browser cookie databases or profiles
- private URL lists
- downloaded or archived media
- unreviewed transcripts and review pairs
- generated correction memory derived from private transcripts

The repository ignore rules cover these paths by default. Check `git status` before every commit.

If cookies are exposed, revoke the affected website sessions immediately, sign in again, and delete the leaked file wherever it was copied. Treat cookies like passwords.

## Reporting a vulnerability

Please use GitHub's private security-advisory reporting for this repository when available. Do not include real cookies, tokens, private media, or private transcript content in a report; use synthetic examples.

Service-side extraction failures and website access-policy changes are usually upstream `yt-dlp` issues rather than security vulnerabilities in this wrapper.
