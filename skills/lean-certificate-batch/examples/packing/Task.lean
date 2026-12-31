/- A shipment is split into independent destinations. Each box holds three units.
   Boxes cannot move between destinations. A plan has one count per input row. -/
namespace Shipping

def Covers (demand plan : List Nat) : Prop :=
  plan.length = demand.length ∧
  ∀ i : Nat, i < demand.length → demand[i]?.getD 0 ≤ 3 * plan[i]?.getD 0

def Goal (demand : List Nat) (budget : Nat) : Prop :=
  ∃ plan : List Nat, Covers demand plan ∧ plan.sum ≤ budget ∧
    ∀ other : List Nat, Covers demand other → plan.sum ≤ other.sum

end Shipping
