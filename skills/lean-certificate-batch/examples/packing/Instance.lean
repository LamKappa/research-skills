import Checker

namespace Shipping

def demand : List Nat := [0, 4, 3, 7]
def proposal : List Nat := [0, 2, 1, 3]

theorem accepted : check demand 6 proposal = true := by decide +kernel

theorem certified : Goal [0, 4, 3, 7] 6 :=
  sound demand 6 proposal accepted

-- Boundary and rejection controls. The general proof lives in Checker.lean.
theorem empty_ok : check [] 0 [] = true := by decide +kernel
theorem truncated : check demand 6 [0, 2, 1] = false := by decide +kernel
theorem trailing : check demand 6 [0, 2, 1, 3, 0] = false := by decide +kernel
theorem wrong_last : check demand 6 [0, 2, 1, 2] = false := by decide +kernel
theorem swapped : check demand 6 [0, 1, 2, 3] = false := by decide +kernel
theorem spare_box : check demand 7 [1, 2, 1, 3] = false := by decide +kernel
theorem too_expensive : check demand 5 proposal = false := by decide +kernel

end Shipping
