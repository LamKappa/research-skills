# Can all groups meet at the same time?

Given finitely many nonempty availability sets, identify conditions under which pairwise intersection yields a common time and construct a witness.

The three groups have availability {1, 2}, {2, 3} and {1, 3}. Their pairs can meet at 2, 3 and 1 respectively, but all three have empty intersection. Two groups alone cannot give this counterexample.

A checkable extra condition is that every set is a nonempty closed bounded interval on the same time axis. There must be at least one group.

Let t be the largest left endpoint. Each interval intersects one starting at t, so its right endpoint is at least t. Its own left endpoint is at most t. Closedness puts t in every interval.

Disconnected sets may or may not admit a common time. The construction above supplies one sufficient condition.
