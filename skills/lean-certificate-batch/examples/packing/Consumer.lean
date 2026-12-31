import Instance

/-- The consumer asks for the original indexed claim, without referring to check. -/
theorem shipment_plan :
    ∃ a : List Nat, a.length = 4 ∧
      (∀ i : Nat, i < 4 → ([0, 4, 3, 7] : List Nat)[i]?.getD 0 ≤ 3 * a[i]?.getD 0) ∧
      a.sum ≤ 6 := by
  obtain ⟨a, ⟨size, each⟩, budget, _⟩ := Shipping.certified
  exact ⟨a, size, each, budget⟩
