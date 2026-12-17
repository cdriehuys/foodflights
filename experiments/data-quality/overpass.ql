[out:json][timeout:300];
nwr[aeroway=aerodrome](33.5,-81.7,37.7,-76.5)->.a;
.a out geom tags;
nwr[aeroway~"^(terminal|apron)$"](33.5,-81.7,37.7,-76.5);
out center tags;
nwr(around.a:1500)[amenity~"^(restaurant|cafe|fast_food|bar|pub)$"];
out center tags;
