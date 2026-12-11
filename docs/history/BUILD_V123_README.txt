4473 Audit Tool v1.2.3 - Windows Build Recovery

WHY THIS RELEASE EXISTS
v1.2.2 was built on Python 3.14 and failed on multiple PCs with PyInstaller runtime errors,
including missing python314.dll / encodings / base library and a missing cryptography Rust binding.
This release changes the BUILD process; store PCs still do not need Python.

HOW TO BUILD
1. On the build PC only, install Python 3.13 64-bit if `py -3.13` is unavailable.
2. Double-click build_exe.bat.
3. The script creates a clean isolated .buildvenv, installs dependencies, verifies cryptography's
   compiled Rust binding, deletes stale build/dist output, and builds a fresh one-file EXE.
4. DO NOT publish immediately. Run dist\4473_Audit_Tool.exe locally first.
5. Open a sample 4473/A&D PDF and test NICS Paste Verification.
6. If those tests pass, copy dist\4473_Audit_Tool.exe into the GitHub repo root,
   replace the old EXE, set version.txt to v1.2.3, commit, and push.

STORE PCs
Do not install Python on store PCs. The EXE remains self-contained and audit processing remains local.
