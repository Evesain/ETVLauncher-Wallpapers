# ETVLauncher wallpapers

Photos of places, for [ETVLauncher](https://github.com/Evesain/ETVLauncher). When "Photos of my area" is on and the TV is online, the launcher shows photos from the place nearest to it. The photos built into the app are still used when the TV is offline or the setting is off.

## Layout

```
places.json                                 every place, with its coordinates (the app reads this first)
<Country>/<Region>/<City>/place.json        the photos of one place: title, subtitle, credit, source
<Country>/<Region>/<City>/day/01.jpg ...    day photos
<Country>/<Region>/<City>/night/01.jpg ...  night photos
```

A place covers the area around its city (`radius_km`, 25 km by default). Automatic sourcing targets seven distinct daytime and seven nighttime photos per place, at most 1920 px wide. A single suitable photo is enough for a partial pack.

## Coverage

One pack per city and one per scenic area, not one per village. About 110 places cover the United Kingdom (England, Scotland, Wales and Northern Ireland). Texas has only 9, because Wikimedia Commons has few good photos of most Texas places; the seed list `tools/seed/texas.json` is longer than the packs that were kept. A pack reaches 20 to 60 km around its centre (`radius_km` in `place.json`), wider in empty country. A TV outside every pack falls back to the photos built into the app and asks for a new pack, which arrives as a pull request.

The place lists are in `tools/seed/` (`uk.json`, `texas.json`). Run `python tools/wallpaper_tool.py seed tools/seed/uk.json --shard 0/4` (and shards 1 to 3 in other windows) to fill the missing ones. It skips places that already have a folder. Review new photos for subject and lighting. Use `python tools/wallpaper_tool.py remove <city> day/02.jpg night/01.jpg` to delete photos from a pack. The tool skips sources in `tools/blocklist.txt`.

`auto` tops up the nearest covering pack or creates a new one. Regional photos show distance from the pack centre. `fill` borrows from packs centred within 35 km (or the pack radius if larger), retaining each original caption. To preview selections without changing the catalogue, use an external work directory, for example `python tools/wallpaper_tool.py auto --lat 36.2083 --lon -115.9839 --place Pahrump --work ../pahrump-preview --dry-run`.

## Credits and licences

The photos come from [Wikimedia Commons](https://commons.wikimedia.org). Only photos that may be reused with credit are used: CC0, public domain, CC BY and CC BY-SA. Nothing is drawn on the pictures. The photographer and licence are in each `place.json` and are shown as text next to the photo in the app. The resized copies here keep the licence of the original (CC BY-SA photos stay CC BY-SA).

## Add a place

You need Python 3 and Pillow (`pip install pillow`).

```
python tools/wallpaper_tool.py find --work work --centre 53.1631,-2.2125 --query Congleton --query "Mow Cop"
```

This searches Commons near the place and writes contact sheets (`work/sheet_day_1.jpg`, `work/sheet_night_1.jpg`, ...). Pick up to seven distinct photos per mode. Then:

```
python tools/wallpaper_tool.py add --work work --country "United Kingdom" --region England --city Congleton \
    --lat 53.1631 --lon -2.2125 --day 149206100="Mow Cop Castle|Mow Cop, Cheshire" --night 58607852="Mow Cop Castle|Mow Cop, Cheshire"
```

The number is the picture's id on the contact sheet. `add` resizes the pictures, writes `place.json` and rebuilds `places.json`.
