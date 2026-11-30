/-! Fixture for lean_api (shape of ArkLib#1617). -/

/-- The even-indexed entries. -/
def evens (v : Fin (n * 2) → α) : Fin n → α := fun i => v ⟨2 * i, by omega⟩

/-- The odd-indexed entries. -/
def odds (v : Fin (n * 2) → α) : Fin n → α := fun i => v ⟨2 * i + 1, by omega⟩

theorem odds_apply (v : Fin (n * 2) → α) (i : Fin n) : odds v i = v ⟨2 * i + 1, by omega⟩ := rfl

/-- Interleaving is the inverse of splitting into `evens` and `odds`. -/
def interleave (a b : Fin n → α) : Fin (n * 2) → α := fun i => if i.val % 2 = 0 then a ⟨i / 2, by omega⟩ else b ⟨i / 2, by omega⟩

theorem interleave_def (a b : Fin n → α) (i : Fin (n * 2)) : interleave a b i = interleave a b i := rfl
