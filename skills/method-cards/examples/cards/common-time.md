# Find a common time by taking the latest start

**Assumptions.** A finite nonempty family of nonempty closed bounded intervals lies on one line. Every pair intersects.

**Method.** Choose an interval with the latest start, t. Every other interval must end at or after t because it intersects that interval. All intervals start at or before t, so they all contain t.

**Test.** For [1, 4], [3, 6] and [2, 3], the witness is 3. If the third interval excludes its right endpoint, check the pairwise premise again.

**Scope.** The argument covers a finite family of closed intervals. Disconnected sets or infinite families need a separate argument.
