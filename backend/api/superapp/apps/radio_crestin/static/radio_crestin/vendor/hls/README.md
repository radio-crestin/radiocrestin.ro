hls.js 1.6.10 (`dist/hls.min.js`), the version the website plays with (web/package.json), for the stream address's
check in the partner widgets (radio_crestin/widgets/stream.py). Apache-2.0: LICENSE. Its last line, a source map
reference, is removed (collectstatic's manifest would look for the map). To update: copy the new `dist/hls.min.js`
and `LICENSE` from the npm package and drop that line again.
