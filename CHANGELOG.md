# Changelog

## 1.2.0

The project is now called **Unpacked**. Databases imported with 1.1 keep working; there is no need to import again.

**Easier to start**
- The Windows download includes Python, so there is nothing to install. Unzip it and double-click `start.bat`.
- Setup happens in the browser: the page finds your package, checks the free disk space, shows the import's
  progress and can cancel it. It replaces the separate launcher window.
- **Try the demo** imports a made-up package, so you can look around before your own data arrives.
- Mac and Linux: `start.command` and `start.sh`.
- Starting Unpacked while it already runs opens the running copy instead of a second one.
- A warning when Unpacked sits in a folder that OneDrive, Dropbox, Google Drive or iCloud syncs.

**Year in review**
- Explains why Discord's Checkpoint can be empty, and that the recap here works for every year anyway.
- Numbers that need a log Discord left out of your package say "not in your package" instead of 0.
- Share card and story cards: names of people and chats are off by default, top words can be turned off,
  and an optional "Made offline with Unpacked" line.

**Other**
- Packages whose activity folder is spelled `modeling` are read like `modelling`.
- Works from folders whose path contains `#`.
- Python 3.10: activity times are read correctly. Before, every activity event lost its time on 3.10.
- The database layout has its own version number, separate from the app's.
- Tests: unit tests on the demo data, run on Windows, macOS and Linux for every change, and a headless-browser check of every page.

## 1.1.0

First public version, as *Discord Data Viewer*.
