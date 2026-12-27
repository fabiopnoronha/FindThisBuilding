/** Offline, attributed basemap. No application database, credentials or photographs. */
import { GeoJSONVT } from "@maplibre/geojson-vt";
import { fromGeojsonVt } from "@maplibre/vt-pbf";
import { DatabaseSync } from "node:sqlite";
import { readFileSync, renameSync } from "node:fs";
import { gzipSync, gunzipSync } from "node:zlib";

const dir = new URL("../backend/data/reference/", import.meta.url);
const extent = 4096,
  minzoom = 9,
  maxzoom = 15;
const layers = {},
  attribution = [];
let west = 180,
  south = 90,
  east = -180,
  north = -90;
function extentOf(p) {
  if (!p?.length) return;
  if (typeof p[0] !== "number") return p.forEach(extentOf);
  west = Math.min(west, p[0]);
  east = Math.max(east, p[0]);
  north = Math.max(north, p[1]);
  south = Math.min(south, p[1]);
}
for (const [name, file] of [
  ["roads", "roads"],
  ["context", "context"],
  ["outlines", "footprints"],
]) {
  const collection = JSON.parse(
    gunzipSync(readFileSync(new URL(file + ".geojson.gz", dir))),
  );
  if (!collection.attribution) throw new Error("Missing attribution");
  attribution.push(collection.attribution);
  for (const f of collection.features) {
    extentOf(f.geometry.coordinates);
    if (name === "outlines") f.properties = {};
  }
  layers[name] = new GeoJSONVT(collection, {
    maxZoom: maxzoom,
    extent,
    tolerance: 3,
    buffer: 80,
  });
}
if (!(west < east && north > south && east - west < 2 && north - south < 2))
  throw new Error("Review regional extent");
function tile(lon, lat, z) {
  const n = 2 ** z;
  return [
    Math.floor(((lon + 180) / 360) * n),
    Math.floor(
      ((1 - Math.asinh(Math.tan((lat * Math.PI) / 180)) / Math.PI) / 2) * n,
    ),
  ];
}
const temp = new URL("map.mbtiles.tmp", dir);
const db = new DatabaseSync(temp);
db.exec("DROP TABLE IF EXISTS metadata; DROP TABLE IF EXISTS tiles; VACUUM");
db.exec(
  "BEGIN; CREATE TABLE metadata(name TEXT PRIMARY KEY, value TEXT); CREATE TABLE tiles(zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB, PRIMARY KEY(zoom_level, tile_column, tile_row)) WITHOUT ROWID;",
);
const put = db.prepare("INSERT INTO tiles VALUES(?,?,?,?)");
const add = db.prepare("INSERT INTO metadata VALUES(?,?)");
const fields = {
  roads: { road: "String", name: "String" },
  context: { kind: "String", name: "String" },
  outlines: {},
};
for (const [k, v] of Object.entries({
  name: "São Paulo · FindThisBuilding",
  format: "pbf",
  type: "overlay",
  version: "1",
  bounds: [west, south, east, north].join(","),
  minzoom,
  maxzoom,
  attribution: attribution.join(" / "),
  json: JSON.stringify({
    vector_layers: Object.entries(fields).map(([id, fields]) => ({
      id,
      fields,
      minzoom: id === "outlines" ? 14 : minzoom,
      maxzoom,
    })),
  }),
}))
  add.run(k, String(v));
let total = 0;
for (let z = minzoom; z <= maxzoom; z++) {
  const [left, top] = tile(west, north, z),
    [right, bottom] = tile(east, south, z);
  for (let x = left; x <= right; x++)
    for (let y = top; y <= bottom; y++) {
      const data = {};
      for (const [k, index] of Object.entries(layers)) {
        if (k === "outlines" && z < 14) continue;
        const part = index.getTile(z, x, y);
        if (!part?.features?.length) continue;
        if (k === "roads" && z < 14) {
          const features = part.features
            .filter(
              (f) =>
                z >= 12 ||
                [
                  "motorway",
                  "trunk",
                  "primary",
                  "secondary",
                  "tertiary",
                ].includes(f.tags?.road),
            )
            .map((f) => ({ ...f, tags: { road: f.tags?.road } }));
          if (features.length) data[k] = { features };
        } else data[k] = part;
      }
      if (!Object.keys(data).length) continue;
      const bytes = fromGeojsonVt(data, { version: 2, extent });
      put.run(z, x, 2 ** z - 1 - y, gzipSync(bytes, { level: 9 }));
      total++;
    }
}
db.exec("COMMIT");
db.close();
renameSync(temp, new URL("map.mbtiles", dir));
console.log(total, "tiles", [west, south, east, north]);
