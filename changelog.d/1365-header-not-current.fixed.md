- **The dashboard's header no longer says "Current" over old data.** When the dashboard could not read a project, the
  banner said that the data was out of date while the header still said "Current" in green. The header now says "Last
  known" while the data shown is recent, and "Stale" once the banner warns that it is out of date. One rule decides for
  both, so they always agree: when a request to the server fails, both say so at once, and both turn into a warning
  once the data shown is a minute old. A project that has not been read even once shows "Unavailable", not "Current".
  (#1365)
