Version 1.3.8 focused fixes
- Multiple handgun 3310.4 counting: require exact PISTOL/REVOLVER/HANDGUN firearm type, not substring matching (PISTOL GRIP FIREARM is excluded).
- Removed Box 24 fallback that counted all firearms as handguns when Section A types were not recognized.
- Added local browser-saved notes for individual report findings.
Remaining work requires original large A&D PDF and corresponding forms: PDF row misalignment, watermarks, buyer-name comparisons, missing dispositions, handwritten attachment correlation, no-date handling and good-form attachment crosschecks.
Note: the Python source compiles. End-to-end tests cannot run in this environment without project dependency pyspellchecker; Windows EXE not tested.
