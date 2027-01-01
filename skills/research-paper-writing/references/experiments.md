# Write numerical estimates and experimental results

Distinguish one calculation on given data, comparison on a fixed test set, an estimate for a population and a theorem for every input. Use existing records; do not rerun research or certificate jobs merely to fill a table. See [claim and evidence correspondence](verification.md).

## Turn an approximation into a justified bound

Work backwards from the target inequality. For a <= b use a reliable upper bound on a and lower bound on b. State the exact quantity, numerical approximation, error justification and remaining margin. Keep discretization, truncation, uncertainty and rounding separate unless a justified bound combines them. Preserve units, norm, scaling and domain. Strict conclusions require positive margin. For example |x-xhat| <= 0.0002 and xhat=0.9999 only imply x <= 1.0001; printing more digits does not imply x < 1. Include any display rounding not already covered.

A numerical residual bounds solution error only through a justified estimate under stated conditions. Finite samples imply continuous coverage only with a proof controlling the intervals between them. Label a trend as an observation, and a conjectural explanation separately.

## Compare methods on the same basis

- Match instances, accuracy or success criterion, budget, hardware, parallelism, versions, preprocessing and timing endpoints. Compare paired runs on the actual same instance. Separate quality, success rate and time.
- Count planned, attempted, successful, timed-out, failed and missing runs. Identify the common completion subset and its denominator. State censoring or penalty rules explicitly; do not fill unknown completion times with invented values. A sum does not determine per-instance wins, median or variation.
- Identify the independent sampling unit, repeats, seeds, aggregation and meaning of error bars. Say which choices used test data. Repeat runs on the same input are different evidence from independently sampled inputs. Without a sampling design, limit claims to observed data. A curve is not itself an asymptotic or causal result.
- Give the authorized data version, environment, command and aggregation meaning. Separate quoting an earlier run, reproducing its summary and a new execution. Source code alone does not establish that it ran.

Example: errors 1 to 0.5 and 100 to 90 yield average relative decrease 30%, whereas the relative decrease in the total error is 10.5/101. Neither calculation is wrong; they weight the two groups differently. Name the intended statistic in the paper.
