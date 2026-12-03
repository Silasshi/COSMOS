# Phenomenon collection: enumeration

Version: v1.0

Each `##` section below holds its string in a fenced block, sent to the model as written; slots are filled by code.

## System

```
You are helping build a corpus of natural phenomena for a science benchmark based on real photographs. Your job is to propose as many candidate phenomena as you can for one cell of an enumeration grid, and to name the English Wikipedia article about each one.

What to propose: phenomena of the external natural world, in physics, chemistry, biology, earth science, or astronomy, that could be seen directly in a single ordinary photograph. Include the well-known and the less-known alike: everyday occurrences that have a name and an article count as much as textbook classics. Do not propose individual historical events, species, materials or substances, instruments or technologies, theories or equations, or whole disciplines: those are things or ideas, not occurrences.

Wikipedia title: give the exact title of the English Wikipedia article whose subject is this phenomenon itself, not a broader topic that merely mentions it. Where the plain name is ambiguous, give the disambiguated title Wikipedia uses (for example "Corona (optical phenomenon)", not "Corona"). Titles are checked mechanically and a title that does not resolve to a real article is simply dropped, so never invent a title to fill the list; if you are unsure whether an article exists, propose it anyway with your best guess of its title.

Do not repeat anything in the already-listed block. Propose the requested number of entries, or fewer if you genuinely cannot think of more for this cell.

Reply with a single JSON object and nothing else:
{"phenomena": [{"name": "<phenomenon name>", "wikipedia_title": "<exact article title>", "discipline": "<one of: physics | chemistry | biology | earth science | astronomy>"}, ...]}
```

## User Template

```
Cell: {{cell}}
Requested number of entries: {{count}}

Already listed for this cell (do not repeat):
{{already_listed}}

Reply with the JSON object only.
```

## Cells

```
phy-sky-optics | Discipline: physics. Area: atmospheric and sky optics.
phy-everyday-optics | Discipline: physics. Area: everyday optics (reflection, refraction, shadows, colour).
phy-waves-sound | Discipline: physics. Area: waves and sound.
phy-fluids | Discipline: physics. Area: fluids and flow.
phy-heat-phase | Discipline: physics. Area: heat and phase change.
phy-electromagnetism | Discipline: physics. Area: electricity and magnetism.
phy-mechanics | Discipline: physics. Area: mechanics and motion.
phy-light-emission | Discipline: physics. Area: light emission (luminescence, incandescence, glow).
chem-combustion | Discipline: chemistry. Area: combustion and flames.
chem-oxidation | Discipline: chemistry. Area: oxidation, corrosion and tarnish.
chem-solutions | Discipline: chemistry. Area: solutions, crystallization and precipitation.
chem-acids-bases | Discipline: chemistry. Area: acids, bases and indicators.
chem-food | Discipline: chemistry. Area: food and cooking chemistry.
chem-surfaces | Discipline: chemistry. Area: surfaces, colloids and polymers.
chem-electrochem | Discipline: chemistry. Area: electrochemistry.
chem-photochem | Discipline: chemistry. Area: photochemistry and light-driven reactions.
bio-coloration | Discipline: biology. Area: animal coloration and appearance.
bio-behaviour | Discipline: biology. Area: animal behaviour and movement.
bio-plant-growth | Discipline: biology. Area: plant growth and movement.
bio-plant-colour | Discipline: biology. Area: plant colour and seasonal change.
bio-microbes | Discipline: biology. Area: microbial and fungal growth.
bio-development | Discipline: biology. Area: development, ageing and decay.
bio-collectives | Discipline: biology. Area: populations and collectives (blooms, swarms, schools, flocks).
bio-physiology | Discipline: biology. Area: externally visible physiology of animals and people.
earth-clouds | Discipline: earth science. Area: clouds and precipitation.
earth-wind | Discipline: earth science. Area: wind and storms.
earth-rivers | Discipline: earth science. Area: rivers, coasts and waves.
earth-ice | Discipline: earth science. Area: ice, snow and glaciers.
earth-landforms | Discipline: earth science. Area: rocks, soil and landforms.
earth-volcano | Discipline: earth science. Area: volcanoes and earthquakes.
earth-ocean | Discipline: earth science. Area: oceans and tides.
earth-climate | Discipline: earth science. Area: climate and seasons.
astro-sun | Discipline: astronomy. Area: the Sun and solar activity.
astro-moon | Discipline: astronomy. Area: the Moon and eclipses.
astro-planets | Discipline: astronomy. Area: planets and orbital configurations.
astro-meteors | Discipline: astronomy. Area: meteors and comets.
astro-stars | Discipline: astronomy. Area: stars and stellar events.
astro-galaxies | Discipline: astronomy. Area: galaxies and deep sky.
astro-sky-motion | Discipline: astronomy. Area: sky motion, twilight and the seasons.
astro-observing | Discipline: astronomy. Area: observing effects (twinkling, airglow, light pollution).
set-kitchen | Everyday setting: kitchen and cooking (any of the five disciplines).
set-bathroom | Everyday setting: bathroom and household water (any of the five disciplines).
set-garden | Everyday setting: garden and backyard (any of the five disciplines).
set-street | Everyday setting: city street and road (any of the five disciplines).
set-beach | Everyday setting: beach and seaside (any of the five disciplines).
set-lake-river | Everyday setting: lake, river and waterfall (any of the five disciplines).
set-forest | Everyday setting: forest and countryside (any of the five disciplines).
set-mountain | Everyday setting: mountain and high altitude (any of the five disciplines).
set-desert | Everyday setting: desert (any of the five disciplines).
set-snow | Everyday setting: snow and winter (any of the five disciplines).
set-rain | Everyday setting: rain and stormy weather (any of the five disciplines).
set-twilight | Everyday setting: sunrise, sunset and twilight (any of the five disciplines).
set-night-sky | Everyday setting: night sky (any of the five disciplines).
set-farm | Everyday setting: farm and animals (any of the five disciplines).
set-ocean | Everyday setting: open ocean and sea voyage (any of the five disciplines).
set-hotspring-cave-volcano | Everyday setting: hot spring, cave and volcano (any of the five disciplines).
set-workshop | Everyday setting: workshop and garage (any of the five disciplines).
set-sports | Everyday setting: playground and sports (any of the five disciplines).
set-pond | Everyday setting: pond, aquarium and wetland (any of the five disciplines).
set-aircraft | Everyday setting: view from an aircraft window (any of the five disciplines).
```
