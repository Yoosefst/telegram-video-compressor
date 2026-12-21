# Telegram Video Compressor

A Telegram bot that compresses videos with FFmpeg.

## Current MVP limitation

This first deploy uses the standard Telegram Bot API. Its `getFile` download limit is 20 MB, so this version is a functional small-file prototype, **not yet the 2 GB release**. Large-file support requires a Local Bot API Server or a different MTProto-based download architecture, plus a storage/queue design.

## Modes

- Auto
- Higher quality
- Balanced
- Smaller file

## Build

GitHub Actions builds and publishes:

`ghcr.io/<github-owner-lowercase>/telegram-video-compressor:latest`

## Environment

Set `BOT_TOKEN` in the hosting platform's secret/environment settings. Never commit the token to GitHub.

Optional:
- `MAX_OUTPUT_MB` (default 49)
- `TEMP_DIR` (default `/tmp/video-jobs`)
- `LOG_LEVEL` (default `INFO`)

## Local run

```bash
docker build -t telegram-video-compressor .
docker run --rm -e BOT_TOKEN='YOUR_TOKEN' telegram-video-compressor
```
