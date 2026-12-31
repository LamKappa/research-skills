# Origin and limitations

The skill and its companion tests adapt Cowork Next 4.0.0rc1+p6fix9 by Cowork Next contributors. The [MIT license](../LICENSE) includes the original copyright notice.

This edition retains the SQLite runtime, sessions, requests, evidence dependencies, pause checks and read-only observation. Changes include a fixed runtime file list, installation preview, ignore rules, English guides and dashboard, an interpreter preflight and synthetic tests. The installer targets new projects. Database migration is outside its scope.

Tests use temporary projects and synthetic messages. Real client event delivery needs a separate check in the actual application. A receipt cannot establish whether a recipient understood a result.
