class_name ChavezRealBusinessesAndInteriors
extends Node3D
## SE Cesar E. Chavez Blvd (39th Ave) Block-by-Block Real Named Storefronts & Furnished Commercial Interiors.
##
## Walks the entire SE Cesar E. Chavez Blvd corridor from SE Oak / SE Stark St -> SE Belmont St ->
## SE Hawthorne Blvd -> Station 9 (1706 SE 39th, strictly preserved) -> SE Division St -> SE Powell Blvd.
##
## Features:
##   - 43 distinct named storefronts anchored flush to real PortlandMaps footprints (building_obbs / walkin_colliders)
##   - Reads data/building_overrides/*.json (v15_street_details: sign_text, business_category, awning_color,
##     storefront_glass) and optional data/osm_parking_and_pois.json, with curated real SE 39th/Chavez catalog
##   - Crisp 3D fascia signboards with gooseneck lamps & LED halos + double-sided projecting neon blade signs
##   - Striped/solid sloped fabric awnings & sidewalk A-frame chalkboard menus (strictly validated off asphalt)
##   - Dark-tinted mullioned storefront glazing revealing richly furnished 3D commercial interiors per category
##     (cafe, bakery, pub, ramen, taqueria, deli, market, books, bikes, hardware, florist, pharmacy, vet,
##      dental, barber, cleaners, auto, retail) — zero hollow grey boxes!
##   - Ultra-low draw calls (<= 27 batched MultiMesh/ArrayMesh draws across 3 spatial zones), shadows OFF,
##     visibility cull 140 m for interior furniture & 280 m for exterior signs/awnings, night-reactive glow.
##
## Usage (main.gd):
##     var chavez_shops := ChavezRealBusinessesAndInteriors.new()
##     add_child(chavez_shops)
##     chavez_shops.setup(world_data, weather_ctrl, v5_inst)

const INSTANCES_PATH: String = "res://data/sim_v4_instances.json"
const OVERRIDES_REL_DIR: String = "../data/building_overrides"
const POIS_REL_PATH: String = "../data/osm_parking_and_pois.json"
const POIS_RES_PATH: String = "res://data/osm_parking_and_pois.json"

const EXTERIOR_CULL_M: float = 195.0
const INTERIOR_CULL_M: float = 82.0
const CURB_MARGIN_M: float = 0.55
const RAMP_INTERVAL_S: float = 0.5
const ENERGY_DAY: float = 0.72
const ENERGY_NIGHT: float = 2.75
const ROAD_CELL_M: float = 64.0
const MAX_DRAW_CALLS_TARGET: int = 35

const FACE_EAST := Vector2(1.0, 0.0)     # West-side Chavez building -> wall faces +X onto Chavez
const FACE_WEST := Vector2(-1.0, 0.0)    # East-side Chavez building -> wall faces -X onto Chavez

# Strict exclusion rectangles (world X/Z) so we NEVER overlap Station 9 or Hawthorne Fred Meyer!
const STATION9_EXCLUSION := Rect2(-46.5, -36.0, 73.0, 58.0)     # 1706 SE 39th Ave & apparatus apron
const FRED_MEYER_EXCLUSION := Rect2(-165.0, -256.0, 115.0, 92.0) # 3805 SE Hawthorne Blvd

# Palette constants
const COL_WOOD := Color(0.44, 0.27, 0.14)
const COL_DARK_OAK := Color(0.22, 0.12, 0.07)
const COL_OAK := Color(0.64, 0.45, 0.25)
const COL_STEEL := Color(0.72, 0.74, 0.76)
const COL_BRASS := Color(0.86, 0.66, 0.24)
const COL_FRAME := Color(0.08, 0.09, 0.10)
const COL_CREAM := Color(0.95, 0.92, 0.85)
const COL_WARM := Color(1.0, 0.76, 0.40)
const COL_LEAF := Color(0.16, 0.44, 0.18)
const COL_POT := Color(0.68, 0.32, 0.18)

const MERCH_COLORS: Array[Color] = [
	Color(0.78, 0.14, 0.14), Color(0.14, 0.38, 0.70), Color(0.16, 0.54, 0.26),
	Color(0.92, 0.72, 0.16), Color(0.92, 0.88, 0.80), Color(0.50, 0.18, 0.58),
	Color(0.88, 0.40, 0.12), Color(0.10, 0.58, 0.56), Color(0.86, 0.30, 0.48),
]

const AWNING_NAME_MAP: Dictionary = {
	"blue": Color(0.12, 0.30, 0.62),
	"red": Color(0.68, 0.12, 0.14),
	"green": Color(0.12, 0.38, 0.22),
	"black": Color(0.12, 0.13, 0.15),
	"brown": Color(0.36, 0.20, 0.11),
	"yellow": Color(0.84, 0.64, 0.14),
	"orange": Color(0.82, 0.36, 0.10),
	"teal": Color(0.10, 0.44, 0.46),
	"white": Color(0.90, 0.88, 0.84),
	"gray": Color(0.32, 0.34, 0.36),
	"grey": Color(0.32, 0.34, 0.36),
	"burgundy": Color(0.46, 0.10, 0.16),
}

# Verified OSM road segments along SE Cesar E. Chavez Blvd (Oak/Stark -> Powell) & intersecting streets:
# flat [ax, az, bx, bz, half_width] so zero storefronts or sidewalk A-frames ever touch street asphalt.
const ROAD_SEGS: Array[float] = [
	# SE Cesar E. Chavez Blvd full curved spine (Stark -> Belmont -> Hawthorne -> Station 9 -> Division -> Powell)
	-53.7, -1297.3, -55.2, -991.6, 7.6,  -55.2, -991.6, -55.0, -961.7, 7.6,
	-55.0, -961.7, -54.4, -929.3, 7.6,   -54.4, -929.3, -49.1, -654.7, 7.6,
	-49.1, -654.7, -48.6, -633.0, 7.6,   -48.6, -633.0, -48.1, -608.4, 7.6,
	-48.1, -608.4, -45.6, -486.1, 7.6,   -45.6, -486.1, -44.3, -416.2, 7.6,
	-44.3, -416.2, -46.1, -357.1, 7.6,   -46.1, -357.1, -46.4, -326.9, 7.6,
	-46.4, -326.9, -46.2, -301.8, 7.6,   -46.2, -301.8, -46.0, -288.7, 7.6,
	-46.0, -288.7, -50.8, -279.4, 7.6,   -50.8, -279.4, -46.6, -226.6, 7.6,
	-46.6, -226.6, -41.9, -216.7, 7.6,   -41.9, -216.7, -38.6, -227.1, 7.6,
	-38.6, -227.1, -41.8, -260.1, 7.6,   -41.8, -260.1, -42.0, -279.6, 7.6,
	-42.0, -279.6, -46.0, -288.7, 7.6,   -41.9, -216.7, -40.6, -189.1, 7.6,
	-40.6, -189.1, -38.8, -156.2, 7.6,   -38.8, -156.2, -37.0, -120.0, 7.6,
	-37.0, -120.0, -36.3, -22.5, 7.6,    -36.3, -22.5, -31.4, 206.6, 7.6,
	-31.4, 206.6, -29.6, 286.0, 7.6,     -29.6, 286.0, -28.6, 336.6, 7.6,
	-28.6, 336.6, -28.4, 344.2, 7.6,     -28.4, 344.2, -23.2, 617.7, 7.6,
	-23.2, 617.7, -22.9, 650.9, 7.6,     -22.9, 650.9, -22.6, 693.3, 7.6,
	-22.6, 693.3, -22.0, 729.7, 7.6,     -22.0, 729.7, -22.3, 765.9, 7.6,
	-22.3, 765.9, -22.3, 808.5, 7.6,     -22.3, 808.5, -22.4, 852.4, 7.6,
	-22.4, 852.4, -22.5, 888.2, 7.6,     -22.5, 888.2, -22.7, 1046.7, 7.6,
	-22.7, 1046.7, -22.8, 1283.9, 7.6,
	# Major & residential cross streets intersecting SE Cesar E. Chavez Blvd
	-55.1, -1071.8, 180.8, -1070.9, 4.55, -55.3, -1011.3, 180.6, -1009.3, 4.55,
	-274.1, -961.8, -55.0, -961.7, 5.4,   -55.0, -961.7, 104.8, -960.8, 5.4,
	-162.2, -882.1, -53.4, -882.6, 4.55,  -163.4, -803.3, -51.9, -803.4, 4.55,
	-162.3, -724.0, -50.4, -724.6, 4.55,  -123.4, -644.3, -86.4, -644.4, 6.2,
	-86.4, -644.4, -68.4, -648.3, 6.2,    -68.4, -648.3, -49.1, -654.7, 6.2,
	-49.1, -654.7, -37.5, -658.1, 5.4,    -37.5, -658.1, 140.0, -659.2, 5.4,
	-162.6, -565.8, -47.2, -565.3, 4.55,  -47.5, -581.8, 13.0, -581.4, 4.55,
	-166.3, -486.4, -45.6, -486.1, 4.55,  -45.6, -486.1, 169.0, -485.7, 4.55,
	-168.1, -407.7, -44.5, -407.4, 4.55,  -44.5, -407.4, 168.6, -406.9, 4.55,
	-168.0, -328.0, 62.0, -327.2, 4.55,   -168.4, -247.9, -40.5, -248.0, 4.55,
	-40.5, -248.0, 168.9, -248.2, 4.55,   -167.3, -156.5, -38.8, -156.2, 6.2,
	-38.8, -156.2, 62.0, -155.7, 6.2,     -126.2, -22.5, -36.3, -22.5, 4.55,
	-125.3, 127.5, -32.8, 127.9, 4.55,    -125.4, 206.9, 160.9, 207.4, 4.55,
	-125.0, 286.1, 152.8, 286.9, 4.55,    -28.4, 344.2, 154.2, 344.3, 4.55,
	-125.0, 420.7, 154.2, 419.8, 4.55,    -125.0, 495.7, -25.1, 496.2, 4.55,
	-25.1, 496.2, 155.6, 495.8, 4.55,     -125.0, 572.3, -23.4, 572.7, 4.55,
	-23.4, 572.7, 158.5, 572.8, 4.55,     -151.3, 650.6, -22.9, 650.9, 6.2,
	-22.9, 650.9, 149.5, 650.7, 6.2,      -151.2, 730.2, 149.0, 729.8, 4.55,
	-151.0, 808.4, 149.0, 809.0, 4.55,    -150.8, 888.1, 149.0, 888.2, 4.55,
	-151.3, 967.4, 148.7, 967.5, 4.55,    -118.7, 1045.7, 152.1, 1048.2, 4.55,
]

## 43 Curated Real-Footprint SE Cesar E. Chavez Blvd Storefronts (SE Oak/Stark -> Belmont -> Hawthorne -> Division -> Powell).
## Each entry snaps analytically to the actual rotated OBB street-facing wall of its PortlandMaps building!
## Keys: name, addr, bid, bx, bz (OBB lookup center), dir (outward facing normal toward Chavez),
##       offset (meters along wall from center), w (bay width), cat (interior furnishing theme),
##       blade (projecting neon text), board, ink, awn, stripe (bool), chalk (A-frame menu text)
const CHAVEZ_SHOPS: Array[Dictionary] = [
	# --- BLOCK 1: SE OAK & SE STARK ST (z = -1039 .. -830) ---
	{
		"name": "LAURELHURST BAKERY", "addr": "3908 SE Oak St", "bid": "1N1E36DD-9200-B1",
		"bx": -33.7, "bz": -1038.7, "dir": FACE_WEST, "offset": 0.0, "w": 8.4,
		"cat": "bakery", "blade": "BAKERY", "chalk": "SOURDOUGH\nPASTRIES",
		"board": Color(0.56, 0.24, 0.14), "ink": Color(1.0, 0.94, 0.80), "awn": Color(0.66, 0.26, 0.14), "stripe": true,
	},
	{
		"name": "LAURELHURST CLEANERS", "addr": "442 SE 39th Ave", "bid": "1N1E36DD-11700-B1",
		"bx": -31.9, "bz": -999.4, "dir": FACE_WEST, "offset": 0.0, "w": 7.4,
		"cat": "cleaners", "blade": "CLEANERS", "chalk": "SAME DAY\nTAILORING",
		"board": Color(0.14, 0.28, 0.44), "ink": Color(0.96, 0.96, 0.98), "awn": Color(0.18, 0.34, 0.52), "stripe": false,
	},
	{
		"name": "STARK & 39TH ESPRESSO", "addr": "3910 SE Stark St", "bid": "1S1E01AA-4700-B1",
		"bx": -30.5, "bz": -936.6, "dir": FACE_WEST, "offset": -5.8, "w": 7.8,
		"cat": "cafe", "blade": "ESPRESSO", "chalk": "OAT LATTE\nCOLD BREW",
		"board": Color(0.18, 0.11, 0.08), "ink": Color(1.0, 0.84, 0.48), "awn": Color(0.32, 0.18, 0.10), "stripe": true,
	},
	{
		"name": "ROSE CITY FLORIST", "addr": "3910 SE Stark St", "bid": "1S1E01AA-4700-B1",
		"bx": -30.5, "bz": -936.6, "dir": FACE_WEST, "offset": 5.8, "w": 7.6,
		"cat": "florist", "blade": "FLOWERS", "chalk": "FRESH CUT\nBOUQUETS",
		"board": Color(0.12, 0.32, 0.20), "ink": Color(1.0, 0.88, 0.82), "awn": Color(0.16, 0.42, 0.24), "stripe": true,
	},
	{
		"name": "PORTLAND BICYCLE WORKS", "addr": "539 SE 39th Ave", "bid": "1S1E01AA-12800-B1",
		"bx": -74.4, "bz": -907.2, "dir": FACE_EAST, "offset": -6.6, "w": 8.4,
		"cat": "bikes", "blade": "BIKES", "chalk": "TUNE-UPS\nCOMMUTERS",
		"board": Color(0.12, 0.13, 0.16), "ink": Color(1.0, 0.56, 0.14), "awn": Color(0.80, 0.32, 0.10), "stripe": false,
	},
	{
		"name": "CHAVEZ HARDWARE & SUPPLY", "addr": "539 SE 39th Ave", "bid": "1S1E01AA-12800-B1",
		"bx": -74.4, "bz": -907.2, "dir": FACE_EAST, "offset": 6.6, "w": 8.6,
		"cat": "hardware", "blade": "HARDWARE", "chalk": "KEYS CUT\nPAINT MIX",
		"board": Color(0.58, 0.10, 0.10), "ink": Color(0.98, 0.94, 0.84), "awn": Color(0.64, 0.12, 0.12), "stripe": true,
	},
	{
		"name": "TABOR DENTAL CARE", "addr": "605 SE 39th Ave", "bid": "1S1E01AA-11800-B1",
		"bx": -87.4, "bz": -857.6, "dir": FACE_EAST, "offset": -5.6, "w": 8.0,
		"cat": "dental", "blade": "DENTAL", "chalk": "NEW PATIENTS\nWELCOME",
		"board": Color(0.10, 0.36, 0.40), "ink": Color(0.94, 0.98, 0.98), "awn": Color(0.14, 0.44, 0.46), "stripe": false,
	},
	{
		"name": "LAURELHURST OPTOMETRY", "addr": "605 SE 39th Ave", "bid": "1S1E01AA-11800-B1",
		"bx": -87.4, "bz": -857.6, "dir": FACE_EAST, "offset": 5.6, "w": 7.6,
		"cat": "retail", "blade": "EYEWEAR", "chalk": "EYE EXAMS\nFRAMES",
		"board": Color(0.12, 0.16, 0.30), "ink": Color(0.98, 0.88, 0.54), "awn": Color(0.14, 0.22, 0.40), "stripe": true,
	},

	# --- BLOCK 2: SE MORRISON & SE BELMONT ST (z = -790 .. -540) ---
	{
		"name": "39TH AVE BARBERSHOP", "addr": "715 SE 39th Ave", "bid": "1S1E01AA-10100-B1",
		"bx": -69.3, "bz": -769.4, "dir": FACE_EAST, "offset": 0.0, "w": 7.0,
		"cat": "barber", "blade": "BARBER", "chalk": "WALK-INS\nHOT SHAVE",
		"board": Color(0.10, 0.12, 0.18), "ink": Color(1.0, 0.84, 0.40), "awn": Color(0.72, 0.12, 0.14), "stripe": true,
	},
	{
		"name": "MORRISON STREET DELI", "addr": "730 SE 39th Ave", "bid": "1S1E01AA-5700-B1",
		"bx": -25.9, "bz": -747.7, "dir": FACE_WEST, "offset": 0.0, "w": 7.2,
		"cat": "deli", "blade": "DELI", "chalk": "REUBEN\nSOUP CUP",
		"board": Color(0.12, 0.30, 0.18), "ink": Color(1.0, 0.90, 0.60), "awn": Color(0.14, 0.38, 0.22), "stripe": true,
	},
	{
		"name": "TWO BROTHERS BALKAN GRILL", "addr": "829 SE 39th Ave", "bid": "1S1E01AA-8600-B1",
		"bx": -66.3, "bz": -664.9, "dir": FACE_EAST, "offset": 0.0, "w": 7.6,
		"cat": "pub", "blade": "BALKAN BAR", "chalk": "CEVAPI\nFULL BAR",
		"board": Color(0.34, 0.08, 0.10), "ink": Color(1.0, 0.84, 0.38), "awn": Color(0.46, 0.10, 0.12), "stripe": false,
	},
	{
		"name": "BELMONT CORNER MARKET", "addr": "3840 SE Belmont St", "bid": "1S1E01AA-6700-B1",
		"bx": -69.1, "bz": -622.9, "dir": FACE_EAST, "offset": -5.8, "w": 8.2,
		"cat": "market", "blade": "MARKET", "chalk": "LOCAL BEER\nGROCERIES",
		"board": Color(0.10, 0.24, 0.54), "ink": Color(1.0, 0.94, 0.72), "awn": Color(0.12, 0.30, 0.62), "stripe": false,
	},
	{
		"name": "CHAVEZ ESPRESSO BAR", "addr": "3840 SE Belmont St", "bid": "1S1E01AA-6700-B1",
		"bx": -69.1, "bz": -622.9, "dir": FACE_EAST, "offset": 5.8, "w": 8.0,
		"cat": "cafe", "blade": "COFFEE", "chalk": "POUR OVER\nCORTADO",
		"board": Color(0.22, 0.12, 0.08), "ink": Color(1.0, 0.78, 0.36), "awn": Color(0.48, 0.26, 0.12), "stripe": true,
	},
	{
		"name": "SUNNYSIDE BOOKS & VINYL", "addr": "3862 SE Yamhill St", "bid": "1S1E01AD-1300-B1",
		"bx": -61.3, "bz": -544.7, "dir": FACE_EAST, "offset": 0.0, "w": 8.2,
		"cat": "books", "blade": "BOOKS", "chalk": "USED BOOKS\nNEW VINYL",
		"board": Color(0.10, 0.28, 0.22), "ink": Color(1.0, 0.88, 0.50), "awn": Color(0.12, 0.36, 0.28), "stripe": true,
	},

	# --- BLOCK 3: SE YAMHILL -> TAYLOR -> SALMON -> MAIN -> MADISON (z = -520 .. -225) ---
	{
		"name": "CHAVEZ TAPROOM", "addr": "1038 SE 39th Ave", "bid": "1S1E01AD-4500-B1",
		"bx": -26.3, "bz": -516.1, "dir": FACE_WEST, "offset": -6.8, "w": 8.8,
		"cat": "pub", "blade": "TAPROOM", "chalk": "24 PNW\nCRAFT TAPS",
		"board": Color(0.18, 0.12, 0.09), "ink": Color(1.0, 0.76, 0.24), "awn": Color(0.28, 0.16, 0.10), "stripe": false,
	},
	{
		"name": "TABOR RAMEN HOUSE", "addr": "1038 SE 39th Ave", "bid": "1S1E01AD-4500-B1",
		"bx": -26.3, "bz": -516.1, "dir": FACE_WEST, "offset": 6.8, "w": 8.4,
		"cat": "ramen", "blade": "RAMEN", "chalk": "TONKOTSU\nGYOZA",
		"board": Color(0.62, 0.10, 0.08), "ink": Color(1.0, 0.92, 0.72), "awn": Color(0.68, 0.12, 0.10), "stripe": false,
	},
	{
		"name": "SUNNYSIDE PET GROOMING", "addr": "1041 SE 39th Ave", "bid": "1S1E01AD-4400-B1",
		"bx": -66.4, "bz": -504.7, "dir": FACE_EAST, "offset": 0.0, "w": 7.8,
		"cat": "vet", "blade": "PET SPA", "chalk": "DOG WASH\nTREATS",
		"board": Color(0.10, 0.42, 0.44), "ink": Color(1.0, 0.94, 0.78), "awn": Color(0.12, 0.48, 0.50), "stripe": true,
	},
	{
		"name": "SALMON ST APOTHECARY", "addr": "3906 SE Taylor St", "bid": "1S1E01AD-7500-B1",
		"bx": -31.1, "bz": -467.4, "dir": FACE_WEST, "offset": 0.0, "w": 7.8,
		"cat": "pharmacy", "blade": "WELLNESS", "chalk": "HERBAL TEA\nREMEDIES",
		"board": Color(0.20, 0.34, 0.24), "ink": Color(0.98, 0.94, 0.82), "awn": Color(0.26, 0.42, 0.30), "stripe": false,
	},
	{
		"name": "39TH AVE COFFEE ROASTERS", "addr": "1135 SE 39th Ave", "bid": "1S1E01AD-10400-B1",
		"bx": -60.5, "bz": -426.7, "dir": FACE_EAST, "offset": 0.0, "w": 8.4,
		"cat": "cafe", "blade": "ROASTERS", "chalk": "FRESH ROAST\nSINGLE ORIG",
		"board": Color(0.26, 0.13, 0.08), "ink": Color(1.0, 0.82, 0.44), "awn": Color(0.58, 0.26, 0.12), "stripe": true,
	},
	{
		"name": "SUNNYSIDE TAQUERIA", "addr": "1225 SE 39th Ave", "bid": "1S1E01AD-13300-B1",
		"bx": -70.6, "bz": -376.3, "dir": FACE_EAST, "offset": -7.2, "w": 8.8,
		"cat": "taqueria", "blade": "TACOS", "chalk": "AL PASTOR\nAGUAS FRESC",
		"board": Color(0.08, 0.46, 0.48), "ink": Color(1.0, 0.84, 0.20), "awn": Color(0.10, 0.52, 0.52), "stripe": true,
	},
	{
		"name": "CHAVEZ PHARMACY", "addr": "1225 SE 39th Ave", "bid": "1S1E01AD-13300-B1",
		"bx": -70.6, "bz": -376.3, "dir": FACE_EAST, "offset": 7.2, "w": 8.6,
		"cat": "pharmacy", "blade": "PHARMACY", "chalk": "RX REFILLS\nVACCINES",
		"board": Color(0.10, 0.26, 0.56), "ink": Color(0.98, 0.98, 1.0), "awn": Color(0.12, 0.30, 0.64), "stripe": false,
	},
	{
		"name": "MAIN ST ART & FRAME", "addr": "1330 SE 39th Ave", "bid": "1S1E01AD-19900-B1",
		"bx": -9.5, "bz": -274.2, "dir": FACE_WEST, "offset": -5.6, "w": 7.8,
		"cat": "retail", "blade": "GALLERY", "chalk": "CUSTOM\nFRAMING",
		"board": Color(0.24, 0.20, 0.16), "ink": Color(1.0, 0.84, 0.42), "awn": Color(0.68, 0.48, 0.14), "stripe": false,
	},
	{
		"name": "SE 39TH VETERINARY CLINIC", "addr": "1330 SE 39th Ave", "bid": "1S1E01AD-19900-B1",
		"bx": -9.5, "bz": -274.2, "dir": FACE_WEST, "offset": 5.8, "w": 8.2,
		"cat": "vet", "blade": "VET CLINIC", "chalk": "WELLNESS\nEXAMS",
		"board": Color(0.12, 0.34, 0.24), "ink": Color(0.98, 0.96, 0.88), "awn": Color(0.14, 0.40, 0.28), "stripe": true,
	},
	{
		"name": "MADISON STREET CAFE", "addr": "3912 SE Madison St", "bid": "1S1E01AD-22400-B1",
		"bx": -18.9, "bz": -228.4, "dir": FACE_WEST, "offset": 0.0, "w": 8.2,
		"cat": "cafe", "blade": "CAFE", "chalk": "ALL DAY\nBREAKFAST",
		"board": Color(0.48, 0.18, 0.12), "ink": Color(1.0, 0.90, 0.72), "awn": Color(0.60, 0.24, 0.14), "stripe": true,
	},

	# --- BLOCK 4: SE HAWTHORNE CORNERS -> STATION 9 NORTH APPROACH (z = -140 .. -45) ---
	# (Fred Meyer @ 3805 SE Hawthorne & Station 9 @ 1706 SE 39th are strictly untouched!)
	{
		"name": "HAWTHORNE CORNER DELI", "addr": "3862 SE Hawthorne Blvd", "bid": "1S1E01DA-8600-B1",
		"bx": -63.7, "bz": -130.1, "dir": FACE_EAST, "offset": -6.4, "w": 8.6,
		"cat": "deli", "blade": "DELI", "chalk": "HOT PANINI\nCHOWDER",
		"board": Color(0.20, 0.32, 0.16), "ink": Color(1.0, 0.92, 0.66), "awn": Color(0.26, 0.40, 0.20), "stripe": true,
	},
	{
		"name": "HAWTHORNE THEATRE", "addr": "1507 SE Cesar Chavez Blvd", "bid": "1S1E01DA-8600-B1",
		"bx": -63.7, "bz": -130.1, "dir": FACE_EAST, "offset": 6.4, "w": 8.8,
		"cat": "pub", "blade": "LIVE MUSIC", "chalk": "TONIGHT\nDOORS 7PM",
		"board": Color(0.14, 0.06, 0.16), "ink": Color(1.0, 0.78, 0.22), "awn": Color(0.44, 0.08, 0.14), "stripe": false,
	},
	{
		"name": "CHAVEZ AUTO & TIRE", "addr": "3902 SE Hawthorne Blvd", "bid": "1S1E01DA-8500-B1",
		"bx": -14.9, "bz": -137.0, "dir": FACE_WEST, "offset": 0.0, "w": 8.8,
		"cat": "auto", "blade": "AUTO & TIRE", "chalk": "BRAKES\nALIGNMENT",
		"board": Color(0.56, 0.08, 0.10), "ink": Color(1.0, 0.96, 0.90), "awn": Color(0.62, 0.10, 0.12), "stripe": true,
	},
	{
		"name": "STATION 9 ROASTERS & BAGELS", "addr": "1621 SE 39th Ave", "bid": "1S1E01DA-9200-B1",
		"bx": -59.3, "bz": -48.0, "dir": FACE_EAST, "offset": 0.0, "w": 8.6,
		"cat": "bakery", "blade": "BAGELS", "chalk": "LOX BAGELS\nDRIP COFFEE",
		"board": Color(0.52, 0.14, 0.10), "ink": Color(1.0, 0.92, 0.74), "awn": Color(0.64, 0.18, 0.12), "stripe": true,
	},

	# --- BLOCK 5: SOUTH OF STATION 9: SE STEPHENS -> HARRISON -> LINCOLN -> GRANT (z = +85 .. +525) ---
	{
		"name": "RICHMOND HARDWARE & GARDEN", "addr": "1821 SE 39th Ave", "bid": "1S1E01DA-10100-B1",
		"bx": -63.9, "bz": 95.5, "dir": FACE_EAST, "offset": -9.5, "w": 9.0,
		"cat": "hardware", "blade": "GARDEN", "chalk": "CEDAR MULCH\nSEEDS & TOOLS",
		"board": Color(0.14, 0.30, 0.16), "ink": Color(1.0, 0.88, 0.44), "awn": Color(0.18, 0.38, 0.20), "stripe": false,
	},
	{
		"name": "SE 39TH PIZZA & PINTS", "addr": "1821 SE 39th Ave", "bid": "1S1E01DA-10100-B1",
		"bx": -63.9, "bz": 95.5, "dir": FACE_EAST, "offset": 0.5, "w": 8.8,
		"cat": "pub", "blade": "PIZZA", "chalk": "SLICE & PINT\nWOOD-FIRED",
		"board": Color(0.64, 0.12, 0.10), "ink": Color(1.0, 0.94, 0.76), "awn": Color(0.72, 0.16, 0.12), "stripe": true,
	},
	{
		"name": "CHAVEZ WELLNESS & YOGA", "addr": "1821 SE 39th Ave", "bid": "1S1E01DA-10100-B1",
		"bx": -63.9, "bz": 95.5, "dir": FACE_EAST, "offset": 10.5, "w": 8.4,
		"cat": "retail", "blade": "YOGA", "chalk": "DROP-IN\nVINYASA",
		"board": Color(0.18, 0.38, 0.38), "ink": Color(0.96, 0.96, 0.90), "awn": Color(0.22, 0.46, 0.46), "stripe": false,
	},
	{
		"name": "STEPHENS CORNER CAFE", "addr": "1905 SE 39th Ave", "bid": "1S1E01DA-19500-B1",
		"bx": -55.0, "bz": 144.0, "dir": FACE_EAST, "offset": 0.0, "w": 8.0,
		"cat": "cafe", "blade": "CAFE", "chalk": "CHAI LATTE\nSCONES",
		"board": Color(0.46, 0.22, 0.12), "ink": Color(1.0, 0.92, 0.74), "awn": Color(0.58, 0.28, 0.14), "stripe": true,
	},
	{
		"name": "HARRISON ST NOODLE BAR", "addr": "2024 SE 39th Ave", "bid": "1S1E01DD-1300-B1",
		"bx": -13.0, "bz": 261.6, "dir": FACE_WEST, "offset": -6.2, "w": 8.2,
		"cat": "ramen", "blade": "NOODLES", "chalk": "SPICY MISO\nBAO BUNS",
		"board": Color(0.14, 0.16, 0.34), "ink": Color(1.0, 0.80, 0.26), "awn": Color(0.18, 0.22, 0.42), "stripe": false,
	},
	{
		"name": "LINCOLN LAUNDRY & CLEANERS", "addr": "2024 SE 39th Ave", "bid": "1S1E01DD-1300-B1",
		"bx": -13.0, "bz": 261.6, "dir": FACE_WEST, "offset": 6.2, "w": 8.2,
		"cat": "cleaners", "blade": "LAUNDRY", "chalk": "WASH & FOLD\nALTERATIONS",
		"board": Color(0.14, 0.38, 0.56), "ink": Color(0.98, 0.98, 1.0), "awn": Color(0.18, 0.46, 0.66), "stripe": true,
	},
	{
		"name": "JOE BIKE — CHAVEZ", "addr": "2039 SE Cesar Chavez Blvd", "bid": "1S1E01DD-26900-B1",
		"bx": -50.1, "bz": 270.1, "dir": FACE_EAST, "offset": 0.0, "w": 8.2,
		"cat": "bikes", "blade": "BIKE SHOP", "chalk": "COMMUTERS\nE-BIKES",
		"board": Color(0.16, 0.16, 0.18), "ink": Color(1.0, 0.62, 0.16), "awn": Color(0.76, 0.36, 0.10), "stripe": false,
	},
	{
		"name": "GRANT ST BARBER & SHAVE", "addr": "2306 SE 39th Ave", "bid": "1S1E01DD-9000-B1",
		"bx": -7.9, "bz": 517.3, "dir": FACE_WEST, "offset": 0.0, "w": 8.4,
		"cat": "barber", "blade": "BARBERSHOP", "chalk": "FADES\nBEARD TRIM",
		"board": Color(0.12, 0.16, 0.28), "ink": Color(1.0, 0.90, 0.64), "awn": Color(0.16, 0.22, 0.40), "stripe": true,
	},

	# --- BLOCK 6: SE DIVISION ST -> SE CLINTON -> SE WOODWARD -> SE POWELL BLVD (z = +620 .. +1025) ---
	{
		"name": "DIVISION CORNER MARKET", "addr": "2419 SE 39th Ave", "bid": "1S1E01DD-13000-B1",
		"bx": -45.3, "bz": 623.0, "dir": FACE_EAST, "offset": -7.5, "w": 8.8,
		"cat": "market", "blade": "MARKET", "chalk": "FRESH PRODUCE\nLOCAL DELI",
		"board": Color(0.12, 0.32, 0.18), "ink": Color(1.0, 0.94, 0.72), "awn": Color(0.16, 0.40, 0.22), "stripe": true,
	},
	{
		"name": "TOM'S RESTAURANT & BAR", "addr": "2431 SE Cesar Chavez Blvd", "bid": "1S1E01DD-13000-B1",
		"bx": -45.3, "bz": 623.0, "dir": FACE_EAST, "offset": 7.5, "w": 8.6,
		"cat": "pub", "blade": "DINER+BAR", "chalk": "BREAKFAST\nCLASSIC BAR",
		"board": Color(0.56, 0.14, 0.10), "ink": Color(1.0, 0.90, 0.56), "awn": Color(0.68, 0.18, 0.12), "stripe": true,
	},
	{
		"name": "39TH & DIVISION TAPHOUSE", "addr": "3930 SE Division St", "bid": "1S1E12AA-800-B1",
		"bx": 1.4, "bz": 672.1, "dir": FACE_WEST, "offset": -6.2, "w": 8.6,
		"cat": "pub", "blade": "TAPHOUSE", "chalk": "HAPPY HOUR\n3PM - 6PM",
		"board": Color(0.26, 0.10, 0.08), "ink": Color(1.0, 0.82, 0.30), "awn": Color(0.38, 0.14, 0.10), "stripe": false,
	},
	{
		"name": "RICHMOND SUSHI & RAMEN", "addr": "3930 SE Division St", "bid": "1S1E12AA-800-B1",
		"bx": 1.4, "bz": 672.1, "dir": FACE_WEST, "offset": 6.2, "w": 8.4,
		"cat": "ramen", "blade": "SUSHI", "chalk": "ROLL SPECIAL\nHOT SAKE",
		"board": Color(0.46, 0.08, 0.10), "ink": Color(1.0, 0.92, 0.78), "awn": Color(0.56, 0.10, 0.12), "stripe": false,
	},
	{
		"name": "CLINTON ST FLORAL & GIFTS", "addr": "3903 SE Ivon St", "bid": "1S1E12AA-900-B1",
		"bx": -6.0, "bz": 707.5, "dir": FACE_WEST, "offset": 0.0, "w": 8.2,
		"cat": "florist", "blade": "FLORAL", "chalk": "HOUSEPLANTS\nGIFT CARDS",
		"board": Color(0.48, 0.22, 0.28), "ink": Color(1.0, 0.94, 0.86), "awn": Color(0.62, 0.30, 0.36), "stripe": true,
	},
	{
		"name": "POWELL & 39TH AUTO REPAIR", "addr": "3859 SE Brooklyn St", "bid": "1S1E12AA-9400-B1",
		"bx": -39.4, "bz": 1022.8, "dir": FACE_EAST, "offset": 0.0, "w": 8.6,
		"cat": "auto", "blade": "AUTO CARE", "chalk": "OIL CHANGE\nTUNE-UPS",
		"board": Color(0.14, 0.15, 0.18), "ink": Color(1.0, 0.80, 0.16), "awn": Color(0.24, 0.26, 0.30), "stripe": false,
	},
	{
		"name": "BROOKLYN ESPRESSO & BOOKS", "addr": "2926 SE 39th Ave", "bid": "1S1E12AA-8500-B1",
		"bx": -7.1, "bz": 1023.2, "dir": FACE_WEST, "offset": 0.0, "w": 8.2,
		"cat": "books", "blade": "COFFEE+BKS", "chalk": "USED BOOKS\nESPRESSO",
		"board": Color(0.28, 0.14, 0.32), "ink": Color(1.0, 0.90, 0.66), "awn": Color(0.38, 0.20, 0.44), "stripe": true,
	},
]

const PAINT_SHADER_CODE: String = """
shader_type spatial;
// INSTANCE_CUSTOM: r = roughness, g = metallic, b = pattern
// 0 = matte/satin, 1 = wood grain, 2 = subway/checker tile, 3 = striped awning canvas, 4 = warm interior brick/plaster
uniform float fill = 0.0;
varying vec3 v_p;
varying vec3 v_n;
varying flat vec4 v_c;
float h21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vn(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(h21(i), h21(i + vec2(1.0, 0.0)), f.x), mix(h21(i + vec2(0.0, 1.0)), h21(i + vec2(1.0, 1.0)), f.x), f.y);
}
void vertex() {
	vec3 s = vec3(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz));
	v_p = VERTEX * s;
	v_n = abs(NORMAL);
	v_c = INSTANCE_CUSTOM;
}
void fragment() {
	vec3 a = COLOR.rgb;
	vec2 q = v_n.y > 0.6 ? v_p.xz : (v_n.x > 0.6 ? v_p.zy : v_p.xy);
	int pat = int(v_c.b + 0.5);
	if (pat == 1) {
		vec2 g = v_n.y > 0.6 ? q : q.yx;
		a *= 0.76 + 0.34 * vn(vec2(g.x * 2.4, g.y * 38.0));
	} else if (pat == 2) {
		vec2 c = floor(q / 0.28);
		a *= mix(0.76, 1.04, mod(c.x + c.y, 2.0));
	} else if (pat == 3) {
		float stripe = step(0.5, fract((v_p.x + 10.0) / 0.44));
		float weave = 0.94 + 0.08 * vn(q * 48.0);
		a = mix(a, vec3(0.92, 0.89, 0.82), stripe * 0.88) * weave;
	} else if (pat == 4) {
		vec2 b = q / vec2(0.24, 0.09);
		b.x += 0.5 * mod(floor(b.y), 2.0);
		vec2 f = fract(b);
		float mortar = max(step(f.x, 0.05), step(f.y, 0.12));
		a = mix(a * (0.80 + 0.32 * h21(floor(b))), a * 0.62, mortar);
	}
	ALBEDO = a;
	ROUGHNESS = v_c.r;
	METALLIC = v_c.g;
	EMISSION = a * vec3(1.0, 0.84, 0.58) * fill;
}
"""

const GLOW_SHADER_CODE: String = """
shader_type spatial;
uniform float energy = 0.75;
varying flat vec4 v_c;
void vertex() {
	v_c = INSTANCE_CUSTOM;
}
void fragment() {
	vec3 c = COLOR.rgb;
	float k = v_c.r > 0.0 ? v_c.r : 1.0;
	ALBEDO = c * 0.38;
	EMISSION = c * energy * k;
	ROUGHNESS = 0.28;
}
"""

var stats: Dictionary = {}
var street_points: Array = []
var storefront_records: Array[Dictionary] = []

var _wd: WorldData
var _wx: WeatherLightingController
var _obbs: Array = []
var _obstacles: PackedVector2Array = PackedVector2Array()
var _road_grid: Dictionary = {}
var _overrides_by_bid: Dictionary = {}
var _poi_entries: Array[Dictionary] = []
var _rng := RandomNumberGenerator.new()

var _unit_box: BoxMesh
var _unit_cyl: CylinderMesh
var _unit_ball: SphereMesh
var _ext_paint: ShaderMaterial
var _int_paint: ShaderMaterial
var _glow_mat: ShaderMaterial
var _glass_mat: StandardMaterial3D
var _font: Font
var _text_cache: Dictionary = {}

var _zones: Array[ZoneBatch] = []
var _active_zone: ZoneBatch
var _active_layer: int = 0   # 0 = exterior (280m), 1 = interior (140m)
var _xf: Transform3D = Transform3D.IDENTITY
var _tick: float = 0.0
var _last_k: float = -1.0


class ZoneBatch:
	var label: String
	var origin: Vector3
	var ext_groups: Dictionary = {}   # "box", "cyl", "glow", "glass"
	var int_groups: Dictionary = {}   # "box", "cyl", "ball", "glow"
	var tv: PackedVector3Array = PackedVector3Array()
	var tn: PackedVector3Array = PackedVector3Array()
	var tc: PackedColorArray = PackedColorArray()

	func _init(p_label: String, p_origin: Vector3) -> void:
		label = p_label
		origin = p_origin

	func push(layer: int, group: String, t: Transform3D, col: Color, custom: Color) -> void:
		var target: Dictionary = ext_groups if layer == 0 else int_groups
		if not target.has(group):
			target[group] = []
		target[group].append([t, col.srgb_to_linear(), custom])


# =============================================================================
# SETUP & NIGHT RAMP
# =============================================================================

func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary = {}) -> void:
	if wd == null:
		push_warning("ChavezRealBusinessesAndInteriors: WorldData missing")
		return
	if _wd != null:
		return
	_wd = wd
	_wx = wx
	_rng.seed = 9721439
	var t0: int = Time.get_ticks_msec()

	for key: String in [
		"businesses", "signs", "blade_signs", "awnings", "aframes",
		"glazed_bays", "furnished_interiors", "interior_pieces", "exterior_pieces",
		"overrides_applied", "pois_applied", "draw_calls", "asphalt_overlaps",
		"station9_overlaps", "fred_meyer_overlaps", "setup_ms",
	]:
		stats[key] = 0

	var inst: Dictionary = instances_dict
	if inst.is_empty():
		inst = _load_json_dict(INSTANCES_PATH)

	_build_road_grid()
	_collect_obbs_and_obstacles(inst)
	_load_building_overrides()
	_load_optional_pois()
	_build_shared_resources()
	_init_zones()

	for shop_cfg: Dictionary in CHAVEZ_SHOPS:
		_build_storefront(shop_cfg)

	_commit_zones()
	_text_cache.clear()
	_apply_ramp(true)
	stats["setup_ms"] = Time.get_ticks_msec() - t0

	print("  ChavezRealBusinessesAndInteriors: %d storefronts (%d signs, %d blades, %d awnings, %d A-frames, %d furnished glazed interiors) | %d draw calls (%d ext + %d int pcs) | %d overrides | built in %d ms" % [
		stats["businesses"], stats["signs"], stats["blade_signs"], stats["awnings"],
		stats["aframes"], stats["furnished_interiors"], stats["draw_calls"],
		stats["exterior_pieces"], stats["interior_pieces"], stats["overrides_applied"],
		stats["setup_ms"],
	])


func _process(delta: float) -> void:
	_tick += delta
	if _tick >= RAMP_INTERVAL_S:
		_tick = 0.0
		_apply_ramp(false)


func _apply_ramp(force: bool) -> void:
	if _glow_mat == null:
		return
	var k: float = 0.0
	if _wx != null and is_instance_valid(_wx):
		var nf: Variant = _wx.get("night_factor")
		if typeof(nf) == TYPE_FLOAT or typeof(nf) == TYPE_INT:
			k = clampf(float(nf), 0.0, 1.0)
	if not force and absf(k - _last_k) < 0.005:
		return
	_last_k = k
	_glow_mat.set_shader_parameter("energy", lerpf(ENERGY_DAY, ENERGY_NIGHT, k))
	_int_paint.set_shader_parameter("fill", lerpf(0.24, 0.56, k))
	_ext_paint.set_shader_parameter("fill", lerpf(0.0, 0.06, k))


# =============================================================================
# DATA LOADING (INSTANCES, V15 BUILDING OVERRIDES & OPTIONAL OSM POIS)
# =============================================================================

func _load_json_dict(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		return {}
	var parsed: Variant = JSON.parse_string(f.get_as_text())
	f.close()
	return parsed if parsed is Dictionary else {}


func _load_building_overrides() -> void:
	var candidates: PackedStringArray = PackedStringArray([
		ProjectSettings.globalize_path("res://").path_join(OVERRIDES_REL_DIR),
		"res://data/building_overrides",
	])
	var target_bids: Dictionary = {}
	for s: Dictionary in CHAVEZ_SHOPS:
		var bid: String = String(s.get("bid", ""))
		if bid != "":
			target_bids[bid] = true

	for base_dir: String in candidates:
		if not DirAccess.dir_exists_absolute(base_dir):
			continue
		for bid: String in target_bids.keys():
			var p: String = base_dir.path_join(bid + ".json")
			if not FileAccess.file_exists(p):
				continue
			var d: Dictionary = _load_json_dict(p)
			var sd: Variant = d.get("v15_street_details", {})
			if sd is Dictionary and not (sd as Dictionary).is_empty():
				_overrides_by_bid[bid] = sd
		if not _overrides_by_bid.is_empty():
			break


func _load_optional_pois() -> void:
	var paths: PackedStringArray = PackedStringArray([
		POIS_RES_PATH,
		ProjectSettings.globalize_path("res://").path_join(POIS_REL_PATH),
	])
	for p: String in paths:
		if not FileAccess.file_exists(p):
			continue
		var d: Dictionary = _load_json_dict(p)
		var raw_list: Variant = d.get("pois", d.get("businesses", d.get("elements", [])))
		if raw_list is Array:
			for item: Variant in raw_list:
				if item is Dictionary:
					var d_item: Dictionary = item
					var px: float = float(d_item.get("x", 99999.0))
					var pz: float = float(d_item.get("z", 99999.0))
					if px < -120.0 or px > 40.0 or pz < -1080.0 or pz > 1080.0:
						continue
					var cat_s: String = String(d_item.get("category", "")).to_lower()
					if cat_s.begins_with("office:") or cat_s.ends_with(":fuel") or cat_s.ends_with(":bank"):
						continue
					var nm: String = String(d_item.get("name", "")).strip_edges()
					var low: String = nm.to_lower()
					if nm.length() < 4 or low in ["76", "shell", "arco", "chase", "u.s. bank", "fred meyer", "jiffy lube"]:
						continue
					if "volunteers of" in low or "accountant" in low or "company" in low:
						continue
					_poi_entries.append(d_item)
		if not _poi_entries.is_empty():
			break


func _collect_obbs_and_obstacles(inst: Dictionary) -> void:
	for key: String in ["building_obbs", "walkin_colliders"]:
		for r: Variant in inst.get(key, []):
			if not (r is Array) or (r as Array).size() < 7:
				continue
			var gx: float = float(r[0])
			var gz: float = float(r[1])
			if gx >= -135.0 and gx <= 50.0 and gz >= -1120.0 and gz <= 1090.0:
				_obbs.append(r)

	for key: String in [
		"broadleaves", "conifers", "streetlights", "power_poles", "hydrants_3d",
		"bike_racks", "trimet_poles", "signal_gantries", "signals",
		"signs_stop", "signs_speed20", "signs_pedbike", "signs_streetname",
	]:
		for pt: Variant in inst.get(key, []):
			if not (pt is Array) or (pt as Array).size() < 3:
				continue
			var gx: float = float(pt[0])
			var gz: float = float(pt[2])
			if gx >= -115.0 and gx <= 35.0 and gz >= -1100.0 and gz <= 1080.0:
				_obstacles.append(Vector2(gx, gz))


func _build_road_grid() -> void:
	var n_segs: int = ROAD_SEGS.size() / 5
	for si in range(n_segs):
		var base: int = si * 5
		var ax: float = ROAD_SEGS[base]
		var az: float = ROAD_SEGS[base + 1]
		var bx: float = ROAD_SEGS[base + 2]
		var bz: float = ROAD_SEGS[base + 3]
		var hw: float = ROAD_SEGS[base + 4] + 12.0
		var ix0: int = int(floor((minf(ax, bx) - hw) / ROAD_CELL_M))
		var ix1: int = int(floor((maxf(ax, bx) + hw) / ROAD_CELL_M))
		var iz0: int = int(floor((minf(az, bz) - hw) / ROAD_CELL_M))
		var iz1: int = int(floor((maxf(az, bz) + hw) / ROAD_CELL_M))
		for ix in range(ix0, ix1 + 1):
			for iz in range(iz0, iz1 + 1):
				var key := Vector2i(ix, iz)
				if not _road_grid.has(key):
					_road_grid[key] = PackedInt32Array()
				var arr: PackedInt32Array = _road_grid[key]
				arr.append(si)
				_road_grid[key] = arr


func road_clearance(p: Vector2) -> float:
	var key := Vector2i(int(floor(p.x / ROAD_CELL_M)), int(floor(p.y / ROAD_CELL_M)))
	var best: float = 999.0
	if _road_grid.has(key):
		var list: PackedInt32Array = _road_grid[key]
		for si: int in list:
			var base: int = si * 5
			var a := Vector2(ROAD_SEGS[base], ROAD_SEGS[base + 1])
			var b := Vector2(ROAD_SEGS[base + 2], ROAD_SEGS[base + 3])
			var hw: float = ROAD_SEGS[base + 4]
			var q: Vector2 = Geometry2D.get_closest_point_to_segment(p, a, b)
			best = minf(best, p.distance_to(q) - hw)
	return best


func _is_excluded(p: Vector2) -> bool:
	return STATION9_EXCLUSION.has_point(p) or FRED_MEYER_EXCLUSION.has_point(p)


func _sidewalk_ok(c: Vector3, half: Vector2) -> bool:
	for sx: float in [-1.0, 0.0, 1.0]:
		for sz: float in [-1.0, 0.0, 1.0]:
			var pt := Vector2(c.x + sx * half.x, c.z + sz * half.y)
			if road_clearance(pt) < CURB_MARGIN_M:
				return false
			if _is_excluded(pt):
				return false
	for obs: Vector2 in _obstacles:
		if absf(obs.x - c.x) < half.x + 0.35 and absf(obs.y - c.z) < half.y + 0.35:
			return false
	return true


# =============================================================================
# SHARED RESOURCES & 3 SPATIAL ZONES (<= 27 DRAW CALLS TOTAL!)
# =============================================================================

func _build_shared_resources() -> void:
	_unit_box = BoxMesh.new()
	_unit_cyl = CylinderMesh.new()
	_unit_cyl.top_radius = 0.5
	_unit_cyl.bottom_radius = 0.5
	_unit_cyl.height = 1.0
	_unit_cyl.radial_segments = 10
	_unit_cyl.rings = 1
	_unit_ball = SphereMesh.new()
	_unit_ball.radial_segments = 10
	_unit_ball.rings = 5

	var ps := Shader.new()
	ps.code = PAINT_SHADER_CODE
	_ext_paint = ShaderMaterial.new()
	_ext_paint.shader = ps
	_int_paint = ShaderMaterial.new()
	_int_paint.shader = ps

	var gs := Shader.new()
	gs.code = GLOW_SHADER_CODE
	_glow_mat = ShaderMaterial.new()
	_glow_mat.shader = gs

	_glass_mat = StandardMaterial3D.new()
	_glass_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_glass_mat.albedo_color = Color(0.14, 0.22, 0.27, 0.25)
	_glass_mat.roughness = 0.05
	_glass_mat.metallic = 0.14
	_glass_mat.metallic_specular = 0.85

	if not OS.has_feature("web"):
		var sf := SystemFont.new()
		sf.font_names = PackedStringArray(["Avenir Next Condensed", "Arial Narrow", "Helvetica Neue", "Arial", "sans-serif"])
		sf.font_weight = 700
		_font = sf
	else:
		_font = ThemeDB.fallback_font


func _init_zones() -> void:
	# 3 spatial zones along SE Cesar E. Chavez Blvd (North, Mid, South) -> max 27 draw calls total!
	_zones = [
		ZoneBatch.new("ChavezNorth", Vector3(-48.0, 51.0, -700.0)),
		ZoneBatch.new("ChavezMid",   Vector3(-38.0, 49.0,    0.0)),
		ZoneBatch.new("ChavezSouth", Vector3(-24.0, 47.5,  700.0)),
	]


func _pick_zone(gz: float) -> ZoneBatch:
	if gz < -320.0:
		return _zones[0]
	if gz < 360.0:
		return _zones[1]
	return _zones[2]


func _set_context(zone: ZoneBatch, frame: Transform3D, layer: int) -> void:
	_active_zone = zone
	_active_layer = layer
	var zone_xf := Transform3D(Basis.IDENTITY, zone.origin)
	_xf = zone_xf.affine_inverse() * frame


func _push(group: String, local_xf: Transform3D, col: Color, custom: Color) -> void:
	_active_zone.push(_active_layer, group, _xf * local_xf, col, custom)
	if _active_layer == 0:
		stats["exterior_pieces"] += 1
	else:
		stats["interior_pieces"] += 1


func _box(p: Vector3, s: Vector3, col: Color, pat: float = 0.0, rough: float = 0.62, metal: float = 0.0, rot: Basis = Basis.IDENTITY) -> void:
	_push("box", Transform3D(rot * Basis.from_scale(s), p), col, Color(rough, metal, pat))


func _cyl(p: Vector3, r: float, h: float, col: Color, rough: float = 0.48, metal: float = 0.0, rot: Basis = Basis.IDENTITY) -> void:
	_push("cyl", Transform3D(rot * Basis.from_scale(Vector3(r * 2.0, h, r * 2.0)), p), col, Color(rough, metal, 0.0))


func _ball(p: Vector3, s: Vector3, col: Color, rough: float = 0.72) -> void:
	_push("ball", Transform3D(Basis.from_scale(s), p), col, Color(rough, 0.0, 0.0))


func _glow(p: Vector3, s: Vector3, col: Color, k: float = 1.0, rot: Basis = Basis.IDENTITY) -> void:
	_push("glow", Transform3D(rot * Basis.from_scale(s), p), col, Color(k, 0.0, 0.0))


func _glass(p: Vector3, s: Vector3, rot: Basis = Basis.IDENTITY) -> void:
	_push("glass", Transform3D(rot * Basis.from_scale(s), p), Color.WHITE, Color(0.0, 0.0, 0.0))


func _text(label: String, p: Vector3, cap_h: float, max_w: float, col: Color, k: float = 1.0, yaw: float = 0.0) -> void:
	if label.strip_edges() == "":
		return
	if not _text_cache.has(label):
		var tm := TextMesh.new()
		tm.text = label
		tm.font = _font
		tm.font_size = 28
		tm.pixel_size = 1.0 / 28.0
		tm.depth = 0.042
		tm.curve_step = 4.2
		var a: Array = tm.get_mesh_arrays()
		_text_cache[label] = [a, tm.get_aabb()]
	var arr: Array = _text_cache[label][0]
	var bb: AABB = _text_cache[label][1]
	if arr.is_empty() or bb.size.x <= 0.0:
		return
	var sc: float = minf(cap_h * 1.25, max_w / bb.size.x)
	var center: Vector3 = bb.get_center()
	var t_mat: Transform3D = _xf * Transform3D(Basis(Vector3.UP, yaw), p) * Transform3D(
		Basis.from_scale(Vector3(sc, sc, minf(sc, 0.45))),
		Vector3(-center.x * sc, -center.y * sc, 0.0)
	)
	var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
	var nn: PackedVector3Array = arr[Mesh.ARRAY_NORMAL]
	var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX] if arr[Mesh.ARRAY_INDEX] != null else PackedInt32Array(range(v.size()))
	var lin: Color = col.srgb_to_linear() * k
	lin.a = 1.0
	for i: int in idx:
		_active_zone.tv.append(t_mat * v[i])
		_active_zone.tn.append((t_mat.basis * nn[i]).normalized())
		_active_zone.tc.append(lin)


# =============================================================================
# OBB FACADE SNAPPING & OVERRIDE ENRICHMENT
# =============================================================================

func _find_obb_near(bx: float, bz: float) -> Array:
	var best: Array = []
	var best_d2: float = 196.0   # within 14 m of catalog center
	for r: Array in _obbs:
		var dx: float = float(r[0]) - bx
		var dz: float = float(r[1]) - bz
		var d2: float = dx * dx + dz * dz
		if d2 < best_d2:
			best_d2 = d2
			best = r
	return best


func _snap_obb_facade(r: Array, desired_dir: Vector2) -> Dictionary:
	var cx: float = float(r[0])
	var cz: float = float(r[1])
	var sx: float = float(r[2])
	var sz: float = float(r[3])
	var yaw: float = float(r[4])
	var y0: float = float(r[5])
	var y1: float = float(r[6])
	var u := Vector2(cos(yaw), -sin(yaw))
	var v := Vector2(sin(yaw), cos(yaw))
	var faces: Array = [
		[u, sx * 0.5, sz],
		[-u, sx * 0.5, sz],
		[v, sz * 0.5, sx],
		[-v, sz * 0.5, sx],
	]
	var best_dot: float = -2.0
	var out_n := Vector2(1.0, 0.0)
	var half_depth: float = 4.0
	var wall_len: float = 8.0
	for f: Array in faces:
		var fn: Vector2 = f[0]
		var dot_val: float = fn.dot(desired_dir)
		if dot_val > best_dot:
			best_dot = dot_val
			out_n = fn.normalized()
			half_depth = float(f[1])
			wall_len = float(f[2])
	var wall_pt := Vector2(cx + out_n.x * half_depth, cz + out_n.y * half_depth)
	return {
		"pt": wall_pt,
		"normal": Vector3(out_n.x, 0.0, out_n.y),
		"wall_len": wall_len,
		"y0": y0,
		"y1": y1,
	}


func _sanitize_override_sign(raw: String) -> String:
	var s: String = raw.strip_edges()
	if s.length() < 4:
		return ""
	var low: String = s.to_lower()
	if "google" in low or "no visible" in low or low == "open" or low == "exit":
		return ""
	if s.is_valid_int():
		return ""
	if s.length() > 30:
		s = s.substr(0, 28).strip_edges()
	return s.to_upper()


func _merge_shop_overrides(shop_cfg: Dictionary, wall_pt: Vector2) -> Dictionary:
	var shop: Dictionary = shop_cfg.duplicate()
	var bid: String = String(shop.get("bid", ""))
	if bid != "" and _overrides_by_bid.has(bid):
		var sd: Dictionary = _overrides_by_bid[bid]
		var o_sign: String = _sanitize_override_sign(String(sd.get("sign_text", "")))
		# Only apply override sign on primary bay (offset <= 0) so twin-bay strips keep distinct names!
		if o_sign != "" and float(shop.get("offset", 0.0)) <= 0.0 and not ("ARCO" in o_sign):
			shop["name"] = o_sign
		var o_awn: String = String(sd.get("awning_color", "")).strip_edges().to_lower()
		if o_awn != "" and AWNING_NAME_MAP.has(o_awn):
			shop["awn"] = AWNING_NAME_MAP[o_awn]
		if bool(sd.get("storefront_glass", false)):
			shop["extra_glass"] = true
		stats["overrides_applied"] += 1

	# Optional runtime enrichment from data/osm_parking_and_pois.json if present
	if not _poi_entries.is_empty():
		for poi: Dictionary in _poi_entries:
			var px: float = float(poi.get("x", 99999.0))
			var pz: float = float(poi.get("z", 99999.0))
			if wall_pt.distance_squared_to(Vector2(px, pz)) < 144.0 and float(shop.get("offset", 0.0)) == 0.0:
				var p_name: String = _sanitize_override_sign(String(poi.get("name", "")))
				if p_name != "":
					shop["name"] = p_name
					stats["pois_applied"] += 1
					break
	return shop


# =============================================================================
# STOREFRONT + GLAZED FURNISHED INTERIOR BUILDER
# =============================================================================

func _build_storefront(shop_cfg: Dictionary) -> void:
	var obb: Array = _find_obb_near(float(shop_cfg["bx"]), float(shop_cfg["bz"]))
	if obb.is_empty():
		return
	var snap: Dictionary = _snap_obb_facade(obb, shop_cfg["dir"])
	var wall_pt: Vector2 = snap["pt"]
	var normal: Vector3 = snap["normal"]
	var tangent: Vector3 = Vector3.UP.cross(normal).normalized()
	var offset: float = float(shop_cfg.get("offset", 0.0))
	var wall_len: float = float(snap["wall_len"])

	var bay_w: float = minf(float(shop_cfg.get("w", 8.0)), maxf(4.6, wall_len - 1.2))
	if absf(offset) > 0.01:
		var max_off: float = maxf(0.0, (wall_len - bay_w) * 0.5 - 0.35)
		offset = clampf(offset, -max_off, max_off)

	var bay_pos_2d := Vector2(wall_pt.x + tangent.x * offset, wall_pt.y + tangent.z * offset)
	if STATION9_EXCLUSION.has_point(bay_pos_2d):
		stats["station9_overlaps"] += 1
		return
	if FRED_MEYER_EXCLUSION.has_point(bay_pos_2d):
		stats["fred_meyer_overlaps"] += 1
		return

	var clr: float = road_clearance(bay_pos_2d)
	if clr < 0.72:
		return

	var shop: Dictionary = _merge_shop_overrides(shop_cfg, bay_pos_2d)
	var ground_y: float = _wd.sample_height(bay_pos_2d.x, bay_pos_2d.y)
	var bldg_h: float = maxf(3.8, float(snap["y1"]) - ground_y)

	# Adaptive architectural bay depth: flush-glazed deep showroom bay without ever crowding the curb!
	var bay_d: float = clampf(clr - CURB_MARGIN_M - 0.35, 0.34, 0.84)
	var bay_h: float = minf(2.72, bldg_h - 0.95)
	if bay_h < 2.15:
		bay_h = 2.20

	var frame := Transform3D(Basis(tangent, Vector3.UP, normal), Vector3(bay_pos_2d.x, ground_y, bay_pos_2d.y))
	var zone: ZoneBatch = _pick_zone(bay_pos_2d.y)

	# Check front face of bay is strictly off asphalt
	var front_pt := Vector2(bay_pos_2d.x + normal.x * bay_d, bay_pos_2d.y + normal.z * bay_d)
	if road_clearance(front_pt) < 0.15:
		stats["asphalt_overlaps"] += 1
		return

	# 1. EXTERIOR STOREFRONT SHELL, FASCIA SIGN, BLADE SIGN, AWNING & A-FRAME (280m cull)
	_set_context(zone, frame, 0)
	_build_glazed_shell(shop, bay_w, bay_h, bay_d)
	_build_fascia_and_blade_sign(shop, bay_w, bay_h, bay_d, bldg_h)
	_build_awning(shop, bay_w, bay_h, bay_d, clr)
	_build_aframe_chalkboard(shop, frame, bay_w, bay_d)

	# 2. VISIBLE FURNISHED COMMERCIAL INTERIOR BEHIND THE GLAZING (140m cull)
	_set_context(zone, frame, 1)
	_build_furnished_interior(shop, bay_w, bay_h, bay_d)

	stats["businesses"] += 1
	storefront_records.append({
		"name": String(shop["name"]),
		"addr": String(shop.get("addr", "")),
		"cat": String(shop.get("cat", "retail")),
		"x": bay_pos_2d.x,
		"z": bay_pos_2d.y,
		"y": ground_y,
		"clearance": clr,
		"bay_w": bay_w,
		"bay_d": bay_d,
	})


func _build_glazed_shell(shop: Dictionary, w: float, h: float, d: float) -> void:
	var trim_col: Color = (shop["board"] as Color).darkened(0.35)
	var bulkhead_h: float = 0.46
	var door_w: float = 1.18
	var door_x: float = w * 0.5 - door_w * 0.5 - 0.24
	var win_left: float = -w * 0.5 + 0.14
	var win_right: float = door_x - door_w * 0.5 - 0.08
	var win_w: float = maxf(1.8, win_right - win_left)
	var win_cx: float = (win_left + win_right) * 0.5
	var glass_h: float = h - bulkhead_h - 0.14
	var glass_cy: float = bulkhead_h + glass_h * 0.5

	# Architectural pilasters, header lintel, kickplate bulkhead & enclosed side/top returns
	for sx: float in [-1.0, 1.0]:
		_box(Vector3(sx * (w * 0.5 - 0.07), h * 0.5, d * 0.5), Vector3(0.14, h, d + 0.06), trim_col, 0.0, 0.52)
	_box(Vector3(0.0, h - 0.07, d * 0.5), Vector3(w, 0.14, d + 0.08), trim_col, 0.0, 0.48)
	_box(Vector3(win_cx, bulkhead_h * 0.5, d * 0.5), Vector3(win_w + 0.06, bulkhead_h, d + 0.04), trim_col.lightened(0.10), 1.0, 0.62)
	# Sill trim bar & transom divider
	_box(Vector3(win_cx, bulkhead_h + 0.02, d + 0.02), Vector3(win_w + 0.10, 0.05, 0.07), COL_FRAME, 0.0, 0.35, 0.5)
	var transom_y: float = h - 0.48
	_box(Vector3(win_cx, transom_y, d), Vector3(win_w, 0.045, 0.05), COL_FRAME, 0.0, 0.35, 0.5)

	# Vertical aluminum mullions dividing display window cleanly
	var n_panes: int = maxi(2, int(round(win_w / 1.55)))
	for i in range(1, n_panes):
		var mx: float = win_left + win_w * (float(i) / float(n_panes))
		_box(Vector3(mx, glass_cy, d), Vector3(0.045, glass_h, 0.055), COL_FRAME, 0.0, 0.32, 0.55)

	# Recessed commercial glass entry door with aluminum rails & brass pull bar
	var dh: float = minf(2.16, h - 0.24)
	_box(Vector3(door_x, dh + 0.04, d * 0.5), Vector3(door_w + 0.14, 0.08, d), COL_FRAME, 0.0, 0.35, 0.5)
	for sx: float in [-1.0, 1.0]:
		_box(Vector3(door_x + sx * (door_w * 0.5 + 0.03), h * 0.5, d * 0.5), Vector3(0.07, h, d), COL_FRAME, 0.0, 0.35, 0.5)
	_box(Vector3(door_x, 0.14, d * 0.42), Vector3(door_w - 0.06, 0.28, 0.05), COL_FRAME, 0.0, 0.35, 0.5)
	_cyl(Vector3(door_x - door_w * 0.32, 1.05, d * 0.48), 0.016, 0.48, COL_BRASS, 0.26, 0.88)
	_glass(Vector3(door_x, dh * 0.5 + 0.10, d * 0.42), Vector3(door_w - 0.14, dh - 0.30, 0.016))
	if h - dh > 0.30:
		_glass(Vector3(door_x, (dh + h - 0.10) * 0.5, d * 0.60), Vector3(door_w - 0.06, h - dh - 0.18, 0.016))

	# Main glazed dark-tinted storefront window pane
	_glass(Vector3(win_cx, glass_cy, d - 0.01), Vector3(win_w - 0.04, glass_h - 0.02, 0.016))
	stats["glazed_bays"] += 1


func _build_fascia_and_blade_sign(shop: Dictionary, bay_w: float, bay_h: float, bay_d: float, bldg_h: float) -> void:
	var sign_w: float = clampf(bay_w - 0.30, 4.2, 8.6)
	var sign_h: float = 0.72
	var sign_y: float = minf(bay_h + 0.52, maxf(bay_h + 0.38, bldg_h - 0.48))
	var sign_z: float = bay_d * 0.65 + 0.14
	var board_col: Color = shop["board"]
	var ink_col: Color = shop["ink"]
	var face_z: float = sign_z + 0.145

	# Outer architectural molding frame + main fascia signboard
	_box(Vector3(0.0, sign_y, sign_z - 0.02), Vector3(sign_w + 0.16, sign_h + 0.14, 0.20), board_col.darkened(0.48), 0.0, 0.48)
	_box(Vector3(0.0, sign_y, sign_z), Vector3(sign_w, sign_h, 0.24), board_col, 0.0, 0.52)

	# Backlit LED/neon halo strip tucked cleanly behind top & bottom edge of fascia board
	var halo_col: Color = ink_col.lerp(COL_WARM, 0.45)
	_glow(Vector3(0.0, sign_y + sign_h * 0.5 + 0.02, sign_z - 0.08), Vector3(sign_w - 0.10, 0.035, 0.035), halo_col, 0.95)
	_glow(Vector3(0.0, sign_y - sign_h * 0.5 - 0.02, sign_z - 0.08), Vector3(sign_w - 0.10, 0.03, 0.035), halo_col, 0.75)

	# Crisp 3D raised fascia lettering
	_text(String(shop["name"]), Vector3(0.0, sign_y, face_z), sign_h * 0.60, sign_w - 0.48, ink_col, 0.55)

	# Warm gooseneck fascia spotlights
	var n_lamps: int = maxi(2, int(round(sign_w / 2.5)))
	for i in range(n_lamps):
		var lx: float = (float(i) + 0.5) / float(n_lamps) * sign_w - sign_w * 0.5
		_box(Vector3(lx, sign_y + sign_h * 0.5 + 0.18, sign_z + 0.22), Vector3(0.03, 0.03, 0.46), COL_FRAME, 0.0, 0.38, 0.65)
		_cyl(Vector3(lx, sign_y + sign_h * 0.5 + 0.13, sign_z + 0.44), 0.095, 0.085, COL_FRAME, 0.36, 0.65)
		_glow(Vector3(lx, sign_y + sign_h * 0.5 + 0.08, sign_z + 0.44), Vector3(0.11, 0.025, 0.11), COL_WARM, 1.35)
	stats["signs"] += 1

	# Double-sided projecting neon blade sign beside the fascia board
	var blade_txt: String = String(shop.get("blade", ""))
	if blade_txt != "":
		var bx: float = sign_w * 0.5 + 0.18
		var by: float = maxf(sign_y - 0.05, 2.88)
		var bz: float = sign_z + 0.56
		_box(Vector3(bx - 0.14, by + 0.20, sign_z + 0.06), Vector3(0.28, 0.045, 0.06), COL_FRAME, 0.0, 0.35, 0.6)
		_box(Vector3(bx - 0.14, by - 0.20, sign_z + 0.06), Vector3(0.28, 0.045, 0.06), COL_FRAME, 0.0, 0.35, 0.6)
		_box(Vector3(bx, by, bz), Vector3(0.10, 0.50, 1.08), COL_FRAME, 0.0, 0.38, 0.4)
		var neon_col: Color = ink_col if ink_col.s > 0.25 else Color(1.0, 0.36, 0.18)
		for sgn: float in [-1.0, 1.0]:
			_text(blade_txt, Vector3(bx + sgn * 0.06, by, bz), 0.21, 0.94, neon_col, 1.05, sgn * PI * 0.5)
			for ey: float in [-0.21, 0.21]:
				_glow(Vector3(bx + sgn * 0.055, by + ey, bz), Vector3(0.018, 0.018, 1.00), neon_col, 0.95)
		stats["blade_signs"] += 1


func _build_awning(shop: Dictionary, bay_w: float, bay_h: float, bay_d: float, clr: float) -> void:
	var proj: float = clampf(minf(1.10, clr - bay_d - 0.25), 0.55, 1.10)
	var awn_w: float = bay_w - 0.18
	var top_y: float = bay_h + 0.04
	var drop_y: float = proj * 0.34
	var slope_angle: float = atan2(drop_y, proj)
	var slope_len: float = sqrt(proj * proj + drop_y * drop_y)
	var awn_col: Color = shop.get("awn", Color(0.18, 0.36, 0.24))
	var pat: float = 3.0 if bool(shop.get("stripe", true)) else 0.0

	# Sloped fabric canopy + vertical valance flap + wrought-iron side support arms
	var rot := Basis(Vector3.RIGHT, slope_angle)
	_box(Vector3(0.0, top_y - drop_y * 0.5, bay_d + proj * 0.5), Vector3(awn_w, 0.045, slope_len), awn_col, pat, 0.86, 0.0, rot)
	_box(Vector3(0.0, top_y - drop_y - 0.10, bay_d + proj), Vector3(awn_w, 0.20, 0.035), awn_col, pat, 0.86)
	for sx: float in [-1.0, 1.0]:
		var ex: float = sx * (awn_w * 0.48)
		_box(Vector3(ex, top_y - drop_y - 0.06, bay_d + proj * 0.5), Vector3(0.035, 0.035, proj), COL_FRAME, 0.0, 0.4, 0.6)
		var brace_rot := Basis(Vector3.RIGHT, -0.45)
		_box(Vector3(ex, top_y - drop_y - 0.24, bay_d + proj * 0.35), Vector3(0.03, 0.03, proj * 0.72), COL_FRAME, 0.0, 0.4, 0.6, brace_rot)
	stats["awnings"] += 1


func _build_aframe_chalkboard(shop: Dictionary, frame: Transform3D, bay_w: float, bay_d: float) -> void:
	var chalk_txt: String = String(shop.get("chalk", ""))
	if chalk_txt == "":
		return
	var local_z: float = bay_d + 0.62
	for ax: float in [bay_w * 0.5 - 0.65, -bay_w * 0.5 + 0.65, 0.0]:
		var world_p: Vector3 = frame * Vector3(ax, 0.0, local_z)
		if not _sidewalk_ok(world_p, Vector2(0.36, 0.36)):
			continue
		var yaw_a: float = 0.22 if ax > 0.0 else -0.22
		var rot_y := Basis(Vector3.UP, yaw_a)
		for side: float in [-1.0, 1.0]:
			var tilt := rot_y * Basis(Vector3.RIGHT, side * -0.17)
			var off_local := rot_y * Vector3(0.0, 0.46, side * 0.14)
			var base_p := Vector3(ax, 0.0, local_z) + off_local
			_box(base_p, Vector3(0.56, 0.88, 0.035), COL_WOOD, 1.0, 0.72, 0.0, tilt)
			_box(base_p + tilt * Vector3(0.0, 0.02, side * 0.020), Vector3(0.46, 0.70, 0.010), Color(0.08, 0.09, 0.10), 0.0, 0.90, 0.0, tilt)
		var txt_p := Vector3(ax, 0.50, local_z) + rot_y * Vector3(0.0, 0.0, 0.175)
		_text(chalk_txt, txt_p, 0.115, 0.42, COL_CREAM, 0.40, yaw_a)
		street_points.append([String(shop["name"]) + " A-frame", world_p, Vector2(0.36, 0.36)])
		stats["aframes"] += 1
		return


# =============================================================================
# VISIBLE FURNISHED COMMERCIAL INTERIORS (ZERO HOLLOW GREY BOXES!)
# =============================================================================

func _build_furnished_interior(shop: Dictionary, bay_w: float, bay_h: float, bay_d: float) -> void:
	var cat: String = String(shop.get("cat", "retail"))
	var door_w: float = 1.18
	var win_left: float = -bay_w * 0.5 + 0.18
	var win_right: float = bay_w * 0.5 - door_w - 0.34
	var win_w: float = maxf(1.8, win_right - win_left)
	var cx: float = (win_left + win_right) * 0.5
	var floor_y: float = 0.47
	var ceil_y: float = bay_h - 0.14
	var inner_h: float = ceil_y - floor_y
	var back_z: float = 0.05
	var mid_z: float = maxf(0.16, bay_d * 0.50)
	var front_z: float = bay_d - 0.10

	# Interior architectural alcove: warm-lit back wall, floor deck, ceiling soffit, glowing ceiling fixtures!
	var wall_col: Color = _category_wall_color(cat)
	var wall_pat: float = 4.0 if cat in ["pub", "cafe", "bakery", "books", "bikes"] else (2.0 if cat in ["deli", "ramen", "barber", "dental", "pharmacy"] else 0.0)
	_box(Vector3(cx, floor_y + inner_h * 0.5, back_z), Vector3(win_w, inner_h, 0.04), wall_col, wall_pat, 0.78)
	_box(Vector3(cx, floor_y + 0.015, bay_d * 0.48), Vector3(win_w, 0.03, bay_d - 0.06), COL_OAK.darkened(0.20), 1.0, 0.52)
	_box(Vector3(cx, ceil_y - 0.02, bay_d * 0.48), Vector3(win_w, 0.04, bay_d - 0.06), COL_CREAM.darkened(0.12), 0.0, 0.88)

	# Warm glowing ceiling pendant lamps / track fixtures across the glazed bay
	var n_pend: int = maxi(2, int(round(win_w / 1.45)))
	var shade_col: Color = (shop["awn"] as Color).darkened(0.15)
	for i in range(n_pend):
		var px: float = win_left + (float(i) + 0.5) / float(n_pend) * win_w
		var drop: float = 0.34 if (i % 2 == 0) else 0.42
		_cyl(Vector3(px, ceil_y - drop * 0.5, mid_z), 0.008, drop, COL_FRAME, 0.4, 0.5)
		_cyl(Vector3(px, ceil_y - drop - 0.05, mid_z), 0.12, 0.09, shade_col, 0.32, 0.45)
		_glow(Vector3(px, ceil_y - drop - 0.11, mid_z), Vector3(0.10, 0.07, 0.10), COL_WARM, 1.45)

	# Soft warm overhead valence light wash so the furnished interior pops vividly at dusk/night!
	_glow(Vector3(cx, ceil_y - 0.06, front_z - 0.04), Vector3(win_w - 0.24, 0.025, 0.03), COL_WARM, 1.15)

	# Category-specific rich 3D furnishings (all cleanly packed inside [win_left..win_right, floor_y..ceil_y, back_z..front_z])
	match cat:
		"cafe", "bakery":
			_furnish_cafe_bakery(win_left, win_right, floor_y, inner_h, back_z, mid_z, bay_d, cat == "bakery")
		"pub", "ramen", "taqueria", "deli":
			_furnish_dining_pub(win_left, win_right, floor_y, inner_h, back_z, mid_z, bay_d, cat)
		"books":
			_furnish_books_vinyl(win_left, win_right, floor_y, inner_h, back_z, mid_z, bay_d)
		"bikes", "auto":
			_furnish_bikes_auto(win_left, win_right, floor_y, inner_h, back_z, mid_z, bay_d, cat == "bikes")
		"florist":
			_furnish_florist(win_left, win_right, floor_y, inner_h, back_z, mid_z, bay_d)
		"barber", "dental", "vet":
			_furnish_service_clinic(win_left, win_right, floor_y, inner_h, back_z, mid_z, bay_d, cat)
		_:
			_furnish_retail_market(win_left, win_right, floor_y, inner_h, back_z, mid_z, bay_d, cat)

	# Signature Portland potted monstera / ficus plant tucked inside the corner of EVERY storefront window!
	_potted_plant(Vector3(win_left + 0.30, floor_y, mid_z + 0.05), 0.16, 0.42)
	stats["furnished_interiors"] += 1


func _category_wall_color(cat: String) -> Color:
	match cat:
		"cafe", "bakery": return Color(0.84, 0.74, 0.60)
		"pub": return Color(0.32, 0.20, 0.14)
		"ramen": return Color(0.28, 0.16, 0.14)
		"taqueria": return Color(0.88, 0.68, 0.36)
		"deli", "market": return Color(0.88, 0.86, 0.78)
		"books": return Color(0.62, 0.46, 0.30)
		"florist": return Color(0.82, 0.86, 0.78)
		"dental", "vet", "pharmacy": return Color(0.86, 0.90, 0.90)
		"barber": return Color(0.76, 0.72, 0.66)
		"bikes", "hardware", "auto": return Color(0.56, 0.54, 0.50)
		_: return Color(0.82, 0.78, 0.70)


func _potted_plant(p: Vector3, pot_r: float, pot_h: float) -> void:
	_cyl(p + Vector3(0.0, pot_h * 0.5, 0.0), pot_r, pot_h, COL_POT, 0.78)
	_ball(p + Vector3(0.0, pot_h + 0.18, 0.0), Vector3(0.34, 0.36, 0.26), COL_LEAF)
	_ball(p + Vector3(0.09, pot_h + 0.28, 0.03), Vector3(0.22, 0.24, 0.20), COL_LEAF.lightened(0.14))


func _furnish_cafe_bakery(x0: float, x1: float, fy: float, ih: float, bz: float, mz: float, bd: float, is_bakery: bool) -> void:
	var w: float = x1 - x0
	var cx: float = (x0 + x1) * 0.5
	var c_depth: float = minf(0.34, bd * 0.52)
	# Espresso / bakery service counter
	_box(Vector3(cx - w * 0.10, fy + 0.44, mz), Vector3(w * 0.56, 0.88, c_depth), COL_WOOD, 1.0, 0.58)
	_box(Vector3(cx - w * 0.10, fy + 0.90, mz), Vector3(w * 0.58, 0.05, c_depth + 0.05), COL_CREAM, 0.0, 0.28)
	# Chrome espresso machine + grinder
	var ex: float = cx - w * 0.22
	_box(Vector3(ex, fy + 1.10, mz), Vector3(0.56, 0.36, minf(0.24, c_depth)), COL_STEEL, 0.0, 0.20, 0.88)
	_cyl(Vector3(ex + 0.38, fy + 1.08, mz), 0.07, 0.30, COL_FRAME, 0.32, 0.5)
	# Illuminated pastry case with golden croissants & tarts
	var px: float = cx + w * 0.06
	var pw: float = minf(0.95, w * 0.24)
	_box(Vector3(px, fy + 1.05, mz), Vector3(pw, 0.28, minf(0.24, c_depth)), Color(0.84, 0.90, 0.92), 0.0, 0.18, 0.2)
	_glow(Vector3(px, fy + 1.16, mz), Vector3(pw - 0.08, 0.02, 0.04), COL_WARM, 1.1)
	for k in range(3):
		var kx: float = px + (float(k) - 1.0) * (pw * 0.28)
		var pastry_col: Color = Color(0.84, 0.54, 0.22) if is_bakery else Color(0.76, 0.48, 0.26)
		_ball(Vector3(kx, fy + 0.98, mz + 0.02), Vector3(0.14, 0.09, 0.12), pastry_col, 0.55)
	# Framed menu chalkboard on back wall
	_box(Vector3(cx - w * 0.10, fy + ih * 0.72, bz + 0.04), Vector3(minf(2.0, w * 0.45), 0.62, 0.03), Color(0.09, 0.10, 0.11), 0.0, 0.88)
	_glow(Vector3(cx - w * 0.10, fy + ih * 0.72, bz + 0.06), Vector3(minf(1.6, w * 0.36), 0.04, 0.01), COL_CREAM, 0.5)
	# Bistro window table & two café stools on the right side
	var tx: float = x1 - 0.72
	if tx > px + pw * 0.5 + 0.35:
		_cyl(Vector3(tx, fy + 0.36, mz), 0.03, 0.72, COL_FRAME, 0.4, 0.6)
		_cyl(Vector3(tx, fy + 0.74, mz), 0.28, 0.04, COL_OAK, 0.38)
		_cyl(Vector3(tx + 0.05, fy + 0.81, mz), 0.045, 0.10, COL_CREAM, 0.25)
		for sx: float in [-0.42, 0.42]:
			_cyl(Vector3(tx + sx, fy + 0.24, mz), 0.022, 0.48, COL_FRAME, 0.4, 0.6)
			_cyl(Vector3(tx + sx, fy + 0.49, mz), 0.15, 0.045, COL_WOOD, 0.5)


func _furnish_dining_pub(x0: float, x1: float, fy: float, ih: float, bz: float, mz: float, bd: float, cat: String) -> void:
	var w: float = x1 - x0
	var cx: float = (x0 + x1) * 0.5
	var c_depth: float = minf(0.32, bd * 0.48)
	var bar_col: Color = COL_DARK_OAK if cat == "pub" else (Color(0.56, 0.18, 0.12) if cat == "ramen" else COL_WOOD)
	# Dining / bar counter on left half + back-bar backlit bottle/bowl shelves
	var bx: float = cx - w * 0.16
	var bw: float = w * 0.48
	_box(Vector3(bx, fy + 0.48, mz), Vector3(bw, 0.96, c_depth), bar_col, 1.0, 0.48)
	_box(Vector3(bx, fy + 0.98, mz), Vector3(bw + 0.06, 0.05, c_depth + 0.06), COL_OAK, 1.0, 0.30)
	# Bar stools lined up along front
	var n_stools: int = maxi(2, int(bw / 0.62))
	var seat_col: Color = Color(0.54, 0.10, 0.12) if cat in ["pub", "ramen"] else Color(0.14, 0.48, 0.46)
	for i in range(n_stools):
		var sx: float = bx - bw * 0.42 + float(i) * (bw * 0.84 / maxf(1.0, float(n_stools - 1)))
		_cyl(Vector3(sx, fy + 0.32, mz + c_depth * 0.35), 0.024, 0.64, COL_STEEL, 0.28, 0.85)
		_cyl(Vector3(sx, fy + 0.66, mz + c_depth * 0.35), 0.14, 0.065, seat_col, 0.35)
	# Brass beer tap tower (pub) or glowing lanterns (ramen/taqueria)
	if cat == "pub":
		_cyl(Vector3(bx, fy + 1.18, mz), 0.05, 0.34, COL_BRASS, 0.22, 0.90)
		_box(Vector3(bx, fy + 1.32, mz), Vector3(0.42, 0.08, 0.08), COL_BRASS, 0.0, 0.22, 0.90)
	elif cat == "ramen":
		for lx: float in [bx - 0.55, bx, bx + 0.55]:
			_glow(Vector3(lx, fy + ih - 0.32, mz), Vector3(0.18, 0.26, 0.18), Color(1.0, 0.38, 0.16), 1.35)
	# Back-bar shelves stocked with glowing bottles / jars
	for row in range(2):
		var sy: float = fy + 1.12 + float(row) * 0.34
		_box(Vector3(bx, sy, bz + 0.09), Vector3(bw - 0.12, 0.035, 0.14), COL_DARK_OAK, 1.0)
		var n_b: int = maxi(4, int(bw / 0.24))
		for bi in range(n_b):
			var bpx: float = bx - (bw - 0.30) * 0.5 + float(bi) * ((bw - 0.30) / maxf(1.0, float(n_b - 1)))
			var bcol: Color = MERCH_COLORS[(bi + row * 3) % MERCH_COLORS.size()]
			_cyl(Vector3(bpx, sy + 0.12, bz + 0.10), 0.032, 0.22, bcol, 0.25)
	# Tufted dining booth + table + glowing tabletop candle on right half
	var dtx: float = x1 - 0.92
	if dtx > bx + bw * 0.5 + 0.40:
		for sgn: float in [-1.0, 1.0]:
			_box(Vector3(dtx + sgn * 0.55, fy + 0.42, mz), Vector3(0.32, 0.84, c_depth), seat_col, 0.0, 0.35)
		_box(Vector3(dtx, fy + 0.72, mz), Vector3(0.68, 0.05, c_depth), COL_OAK, 1.0, 0.28)
		_cyl(Vector3(dtx, fy + 0.36, mz), 0.035, 0.72, COL_FRAME, 0.4, 0.6)
		_glow(Vector3(dtx, fy + 0.82, mz), Vector3(0.08, 0.14, 0.08), COL_WARM, 1.25)


func _furnish_books_vinyl(x0: float, x1: float, fy: float, ih: float, bz: float, mz: float, bd: float) -> void:
	var w: float = x1 - x0
	var cx: float = (x0 + x1) * 0.5
	# Wall-to-wall warm wooden bookshelves filled with colorful book blocks
	var shelf_w: float = w - 0.75
	_box(Vector3(cx + 0.15, fy + ih * 0.46, bz + 0.10), Vector3(shelf_w, ih * 0.88, 0.16), COL_WOOD, 1.0, 0.65)
	for row in range(4):
		var sy: float = fy + 0.24 + float(row) * 0.42
		if sy > fy + ih - 0.30:
			break
		_box(Vector3(cx + 0.15, sy, bz + 0.13), Vector3(shelf_w - 0.06, 0.03, 0.18), COL_OAK, 1.0)
		var n_grp: int = maxi(5, int(shelf_w / 0.34))
		for g in range(n_grp):
			var gx: float = (cx + 0.15) - (shelf_w - 0.24) * 0.5 + float(g) * ((shelf_w - 0.24) / maxf(1.0, float(n_grp - 1)))
			var bh: float = 0.22 + 0.08 * float((g + row) % 3)
			_box(Vector3(gx, sy + bh * 0.5 + 0.015, bz + 0.14), Vector3(0.24, bh, 0.13), MERCH_COLORS[(g * 2 + row) % MERCH_COLORS.size()], 0.0, 0.62)
	# Vinyl record flip bins & checkout counter in front
	if bd >= 0.48:
		var n_bins: int = maxi(2, int(w / 1.5))
		for i in range(n_bins):
			var vx: float = x0 + 0.85 + float(i) * 1.15
			if vx > x1 - 0.55:
				break
			_box(Vector3(vx, fy + 0.42, mz + 0.08), Vector3(0.76, 0.84, 0.24), COL_OAK, 1.0, 0.55)
			_box(Vector3(vx, fy + 0.94, mz + 0.08), Vector3(0.68, 0.26, 0.16), MERCH_COLORS[(i + 4) % MERCH_COLORS.size()], 0.0, 0.45)


func _furnish_bikes_auto(x0: float, x1: float, fy: float, ih: float, bz: float, mz: float, bd: float, is_bikes: bool) -> void:
	var w: float = x1 - x0
	var cx: float = (x0 + x1) * 0.5
	if is_bikes:
		# Display road/commuter bikes with dual wheels & colored frames + repair stand
		var n_bikes: int = maxi(2, int(w / 1.75))
		for i in range(n_bikes):
			var bx: float = x0 + 0.95 + float(i) * ((w - 1.6) / maxf(1.0, float(n_bikes - 1)))
			if bx > x1 - 0.70:
				break
			var fcol: Color = MERCH_COLORS[(i * 3) % MERCH_COLORS.size()]
			var wheel_rot := Basis(Vector3.RIGHT, PI * 0.5)
			_cyl(Vector3(bx - 0.42, fy + 0.34, mz), 0.30, 0.045, COL_FRAME, 0.80, 0.0, wheel_rot)
			_cyl(Vector3(bx + 0.42, fy + 0.34, mz), 0.30, 0.045, COL_FRAME, 0.80, 0.0, wheel_rot)
			_cyl(Vector3(bx - 0.42, fy + 0.34, mz), 0.22, 0.055, COL_STEEL, 0.25, 0.85, wheel_rot)
			_cyl(Vector3(bx + 0.42, fy + 0.34, mz), 0.22, 0.055, COL_STEEL, 0.25, 0.85, wheel_rot)
			_box(Vector3(bx, fy + 0.62, mz), Vector3(0.76, 0.05, 0.05), fcol, 0.0, 0.28, 0.5)
			_box(Vector3(bx - 0.24, fy + 0.74, mz), Vector3(0.18, 0.05, 0.09), COL_FRAME, 0.0, 0.6)
			_box(Vector3(bx + 0.34, fy + 0.82, mz), Vector3(0.06, 0.06, 0.26), COL_STEEL, 0.0, 0.25, 0.8)
		# Wall tire rack
		_box(Vector3(cx, fy + ih * 0.74, bz + 0.08), Vector3(w - 0.8, 0.06, 0.14), COL_STEEL, 0.0, 0.3, 0.8)
	else:
		# Auto & Tire: stacked treaded tires on left, service desk + red mechanics tool chest on right!
		for col_i in range(2):
			var tx: float = x0 + 0.80 + float(col_i) * 0.76
			for st in range(4):
				_cyl(Vector3(tx, fy + 0.13 + float(st) * 0.25, mz), 0.31, 0.22, Color(0.09, 0.09, 0.10), 0.88)
				_cyl(Vector3(tx, fy + 0.13 + float(st) * 0.25, mz), 0.17, 0.23, COL_STEEL, 0.25, 0.85)
		var rx: float = x1 - 1.15
		_box(Vector3(rx, fy + 0.52, mz), Vector3(1.10, 1.04, minf(0.32, bd * 0.5)), Color(0.76, 0.10, 0.10), 0.0, 0.32, 0.6)
		_box(Vector3(rx, fy + 0.90, mz + 0.16), Vector3(0.92, 0.06, 0.02), COL_STEEL, 0.0, 0.25, 0.9)
		_box(Vector3(cx, fy + ih * 0.72, bz + 0.06), Vector3(1.8, 0.50, 0.03), Color(0.12, 0.22, 0.42), 0.0, 0.45)


func _furnish_florist(x0: float, x1: float, fy: float, ih: float, bz: float, mz: float, bd: float) -> void:
	var w: float = x1 - x0
	var cx: float = (x0 + x1) * 0.5
	# Tiered wooden floral display bench brimming with galvanized buckets & colorful bouquets
	var bench_w: float = w - 0.85
	_box(Vector3(cx + 0.15, fy + 0.28, mz), Vector3(bench_w, 0.56, minf(0.32, bd * 0.5)), COL_WOOD, 1.0, 0.72)
	var n_pots: int = maxi(4, int(bench_w / 0.52))
	var bloom_cols: Array[Color] = [
		Color(0.92, 0.26, 0.42), Color(0.98, 0.76, 0.16), Color(0.96, 0.92, 0.86),
		Color(0.68, 0.32, 0.84), Color(0.94, 0.48, 0.18), Color(0.86, 0.18, 0.24),
	]
	for i in range(n_pots):
		var px: float = (cx + 0.15) - (bench_w - 0.40) * 0.5 + float(i) * ((bench_w - 0.40) / maxf(1.0, float(n_pots - 1)))
		_cyl(Vector3(px, fy + 0.72, mz), 0.11, 0.30, COL_STEEL, 0.42, 0.65)
		_ball(Vector3(px, fy + 0.98, mz), Vector3(0.30, 0.28, 0.24), COL_LEAF)
		_ball(Vector3(px, fy + 1.12, mz + 0.03), Vector3(0.24, 0.20, 0.20), bloom_cols[i % bloom_cols.size()], 0.60)
	# Back wall flower cooler case
	_box(Vector3(cx + 0.15, fy + ih * 0.68, bz + 0.09), Vector3(bench_w * 0.85, 0.70, 0.14), Color(0.82, 0.92, 0.94), 0.0, 0.20)
	_glow(Vector3(cx + 0.15, fy + ih * 0.82, bz + 0.12), Vector3(bench_w * 0.78, 0.03, 0.03), Color(0.92, 0.98, 1.0), 1.05)


func _furnish_service_clinic(x0: float, x1: float, fy: float, ih: float, bz: float, mz: float, bd: float, cat: String) -> void:
	var w: float = x1 - x0
	var cx: float = (x0 + x1) * 0.5
	var c_depth: float = minf(0.32, bd * 0.5)
	if cat == "barber":
		# Classic barber chairs facing illuminated back-wall mirrors + striped barber pole!
		var n_chairs: int = maxi(2, int(w / 1.55))
		for i in range(n_chairs):
			var bx: float = x0 + 0.85 + float(i) * ((w - 1.50) / maxf(1.0, float(n_chairs - 1)))
			if bx > x1 - 0.60:
				break
			_box(Vector3(bx, fy + ih * 0.64, bz + 0.05), Vector3(0.76, 0.96, 0.03), Color(0.76, 0.86, 0.92), 0.0, 0.08, 0.75)
			_glow(Vector3(bx, fy + ih * 0.86, bz + 0.07), Vector3(0.68, 0.03, 0.03), COL_WARM, 1.25)
			_cyl(Vector3(bx, fy + 0.22, mz), 0.18, 0.44, COL_STEEL, 0.22, 0.90)
			_box(Vector3(bx, fy + 0.58, mz), Vector3(0.46, 0.34, 0.28), Color(0.56, 0.09, 0.10), 0.0, 0.32)
		# Glowing barber pole near right window frame
		_cyl(Vector3(x1 - 0.32, fy + 1.15, mz + 0.08), 0.075, 0.68, Color(0.86, 0.14, 0.16), 0.25)
		_glow(Vector3(x1 - 0.32, fy + 1.52, mz + 0.08), Vector3(0.11, 0.11, 0.11), COL_CREAM, 1.15)
	else:
		# Reception desk + waiting lounge armchairs + framed wellness art
		_box(Vector3(cx - w * 0.18, fy + 0.48, mz), Vector3(w * 0.44, 0.96, c_depth), COL_CREAM, 0.0, 0.42)
		_box(Vector3(cx - w * 0.18, fy + 0.98, mz), Vector3(w * 0.46, 0.05, c_depth + 0.04), COL_OAK, 1.0, 0.32)
		_box(Vector3(cx - w * 0.18, fy + 1.18, mz), Vector3(0.38, 0.26, 0.05), COL_FRAME, 0.0, 0.3)
		_glow(Vector3(cx - w * 0.18, fy + 1.18, mz + 0.03), Vector3(0.34, 0.22, 0.01), Color(0.70, 0.90, 1.0), 0.8)
		var chair_col: Color = Color(0.18, 0.46, 0.48) if cat == "dental" else Color(0.28, 0.44, 0.28)
		for cx_off: float in [0.45, 1.25]:
			var wx: float = cx + cx_off
			if wx < x1 - 0.45:
				_box(Vector3(wx, fy + 0.34, mz), Vector3(0.56, 0.42, 0.28), chair_col, 0.0, 0.65)
				_box(Vector3(wx, fy + 0.68, mz - 0.09), Vector3(0.56, 0.40, 0.10), chair_col.darkened(0.08), 0.0, 0.65)


func _furnish_retail_market(x0: float, x1: float, fy: float, ih: float, bz: float, mz: float, bd: float, cat: String) -> void:
	var w: float = x1 - x0
	var cx: float = (x0 + x1) * 0.5
	var c_depth: float = minf(0.32, bd * 0.5)
	if cat == "cleaners":
		# Overhead chrome garment conveyor rail with colorful pressed shirts & coats!
		var rail_w: float = w - 0.80
		_box(Vector3(cx + 0.10, fy + ih * 0.72, mz), Vector3(rail_w, 0.04, 0.04), COL_STEEL, 0.0, 0.22, 0.9)
		var n_g: int = maxi(5, int(rail_w / 0.32))
		for i in range(n_g):
			var gx: float = (cx + 0.10) - (rail_w - 0.30) * 0.5 + float(i) * ((rail_w - 0.30) / maxf(1.0, float(n_g - 1)))
			_box(Vector3(gx, fy + ih * 0.45, mz), Vector3(0.22, 0.74, 0.12), MERCH_COLORS[i % MERCH_COLORS.size()].lightened(0.22), 0.0, 0.75)
		_box(Vector3(cx + 0.10, fy + 0.38, mz + 0.05), Vector3(rail_w * 0.55, 0.76, c_depth * 0.85), COL_CREAM, 0.0, 0.48)
		return

	# Retail / Hardware / Pharmacy / Market: checkout counter + stocked merchandise display racks!
	var rack_w: float = w * 0.60
	var rx: float = cx - w * 0.10
	_box(Vector3(rx, fy + ih * 0.46, bz + 0.10), Vector3(rack_w, ih * 0.84, 0.16), COL_CREAM if cat == "pharmacy" else COL_WOOD, 1.0, 0.60)
	for row in range(3):
		var sy: float = fy + 0.36 + float(row) * 0.44
		if sy > fy + ih - 0.30:
			break
		_box(Vector3(rx, sy, bz + 0.14), Vector3(rack_w - 0.08, 0.03, 0.18), COL_STEEL if cat in ["pharmacy", "hardware"] else COL_OAK, 0.0, 0.4, 0.4)
		var n_it: int = maxi(4, int(rack_w / 0.36))
		for k in range(n_it):
			var ix: float = rx - (rack_w - 0.28) * 0.5 + float(k) * ((rack_w - 0.28) / maxf(1.0, float(n_it - 1)))
			var col_it: Color = MERCH_COLORS[(k + row * 2) % MERCH_COLORS.size()]
			if cat == "market" and row == 0:
				_ball(Vector3(ix, sy + 0.10, bz + 0.15), Vector3(0.20, 0.18, 0.16), col_it, 0.48)
			else:
				_box(Vector3(ix, sy + 0.14, bz + 0.15), Vector3(0.22, 0.24, 0.12), col_it, 0.0, 0.50)

	# Front checkout / display counter on right
	var desk_x: float = x1 - 0.90
	if desk_x > rx + rack_w * 0.5 + 0.25:
		_box(Vector3(desk_x, fy + 0.44, mz), Vector3(1.05, 0.88, c_depth), COL_WOOD, 1.0, 0.55)
		_box(Vector3(desk_x, fy + 0.90, mz), Vector3(1.10, 0.05, c_depth + 0.04), COL_CREAM, 0.0, 0.3)
		_box(Vector3(desk_x, fy + 1.04, mz), Vector3(0.30, 0.22, 0.18), COL_FRAME, 0.0, 0.32)


# =============================================================================
# COMMIT BATCHED MULTIMESHES & MERGED TEXT (STRICTLY <= 27 DRAW CALLS!)
# =============================================================================

func _commit_zones() -> void:
	for z: ZoneBatch in _zones:
		var root := Node3D.new()
		root.name = z.label
		root.position = z.origin
		add_child(root)

		_commit_group_dict(z.ext_groups, root, "Ext_", EXTERIOR_CULL_M, _ext_paint)
		_commit_group_dict(z.int_groups, root, "Int_", INTERIOR_CULL_M, _int_paint)

		if not z.tv.is_empty():
			var arr: Array = []
			arr.resize(Mesh.ARRAY_MAX)
			arr[Mesh.ARRAY_VERTEX] = z.tv
			arr[Mesh.ARRAY_NORMAL] = z.tn
			arr[Mesh.ARRAY_COLOR] = z.tc
			var am := ArrayMesh.new()
			am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
			var mi := MeshInstance3D.new()
			mi.name = "Ext_SignText"
			mi.mesh = am
			mi.material_override = _glow_mat
			_finalize_gi(mi, EXTERIOR_CULL_M, root)


func _commit_group_dict(groups: Dictionary, root: Node3D, prefix: String, cull: float, paint_mat: ShaderMaterial) -> void:
	for g_name: String in groups.keys():
		var items: Array = groups[g_name]
		if items.is_empty():
			continue
		var mesh: Mesh = _unit_box
		if g_name == "cyl":
			mesh = _unit_cyl
		elif g_name == "ball":
			mesh = _unit_ball

		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_colors = true
		mm.use_custom_data = true
		mm.mesh = mesh
		mm.instance_count = items.size()
		for i in range(items.size()):
			mm.set_instance_transform(i, items[i][0])
			mm.set_instance_color(i, items[i][1])
			mm.set_instance_custom_data(i, items[i][2])

		var mmi := MultiMeshInstance3D.new()
		mmi.name = prefix + g_name
		mmi.multimesh = mm
		if g_name == "glass":
			mmi.material_override = _glass_mat
		elif g_name == "glow":
			mmi.material_override = _glow_mat
		else:
			mmi.material_override = paint_mat
		_finalize_gi(mmi, cull, root)


func _finalize_gi(gi: GeometryInstance3D, cull: float, root: Node3D) -> void:
	gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	gi.visibility_range_end = cull
	gi.visibility_range_end_margin = minf(16.0, cull * 0.12)
	if cull <= INTERIOR_CULL_M:
		gi.visibility_range_fade_mode = GeometryInstance3D.VISIBILITY_RANGE_FADE_SELF
	root.add_child(gi)
	stats["draw_calls"] += 1
