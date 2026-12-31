import Task

namespace Shipping

/-- Enough capacity, with strictly less than a whole spare box. -/
def rowOK (units boxes : Nat) : Bool :=
  decide (units ≤ 3 * boxes ∧ 3 * boxes < units + 3)

/-- Read both lists in lockstep. Leftover data on either side are rejected. -/
def rowsOK : List Nat → List Nat → Bool
  | [], [] => true
  | d :: ds, a :: as => rowOK d a && rowsOK ds as
  | _, _ => false

def check (demand : List Nat) (budget : Nat) (plan : List Nat) : Bool :=
  rowsOK demand plan && decide (plan.sum ≤ budget)

/-- An accepted row uses no more boxes than any feasible alternative. -/
theorem row_min {d a b : Nat} (ok : rowOK d a = true) (enough : d ≤ 3 * b) :
    a ≤ b := by
  have bounds : d ≤ 3 * a ∧ 3 * a < d + 3 := of_decide_eq_true ok
  omega

theorem covers_cons {d a : Nat} {ds as : List Nat} :
    Covers (d :: ds) (a :: as) ↔ d ≤ 3 * a ∧ Covers ds as := by
  constructor
  · rintro ⟨len, allRows⟩
    refine ⟨?_, Nat.succ.inj len, ?_⟩
    · simpa using allRows 0 (Nat.succ_pos _)
    · intro i hi
      simpa using allRows (i + 1) (Nat.succ_lt_succ hi)
  · rintro ⟨head, len, tail⟩
    refine ⟨congrArg Nat.succ len, ?_⟩
    intro i hi
    cases i with
    | zero => simpa using head
    | succ i => simpa using tail i (Nat.lt_of_succ_lt_succ hi)

/-- Both conclusions concern the same proposal, including zero-demand rows. -/
theorem rows_sound (demand plan : List Nat) (ok : rowsOK demand plan = true) :
    Covers demand plan ∧ ∀ other : List Nat, Covers demand other → plan.sum ≤ other.sum := by
  induction demand generalizing plan with
  | nil =>
    cases plan with
    | nil =>
      exact ⟨⟨rfl, fun i hi => False.elim (Nat.not_lt_zero i hi)⟩,
             fun _ _ => Nat.zero_le _⟩
    | cons => simp [rowsOK] at ok
  | cons d ds ih =>
    cases plan with
    | nil => simp [rowsOK] at ok
    | cons a rest =>
      obtain ⟨first, more⟩ := Bool.and_eq_true_iff.mp ok
      obtain ⟨feasible, best⟩ := ih rest more
      have capacity : d ≤ 3 * a ∧ 3 * a < d + 3 := of_decide_eq_true first
      refine ⟨covers_cons.mpr ⟨capacity.1, feasible⟩, ?_⟩
      intro other h
      cases other with
      | nil => simp [Covers] at h
      | cons b bs =>
        obtain ⟨enough, tail⟩ := covers_cons.mp h
        simpa only [List.sum_cons] using Nat.add_le_add (row_min first enough) (best bs tail)

/-- The proposal may come from any source. Only the equality needs computation. -/
theorem sound (demand : List Nat) (budget : Nat) (plan : List Nat)
    (ok : check demand budget plan = true) : Goal demand budget := by
  obtain ⟨rows, bound⟩ := Bool.and_eq_true_iff.mp ok
  obtain ⟨covers, best⟩ := rows_sound demand plan rows
  exact ⟨plan, covers, of_decide_eq_true bound, best⟩

end Shipping
