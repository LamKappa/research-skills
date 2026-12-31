import Lean

/- Public certificate policy v1.0. Run this command in a separate file after
   importing the modules under review. It checks the explicitly listed scope. -/
open Lean Elab Command

namespace CertificateAudit

private def permitted : List Name := [`propext, `Quot.sound, `Classical.choice]

private def inspectAxioms (decl : Name) : CommandElabM (Array Name) := do
  let deps ← Lean.collectAxioms decl
  let unexpected := deps.filter (fun name => !(permitted.contains name))
  if !unexpected.isEmpty then
    throwError "Certificate audit rejected {decl}. Unapproved axioms {unexpected.toList}"
  return deps

private def namesOf (ids : Array (TSyntax `ident)) : CommandElabM (Array Name) := do
  let names := ids.map (·.getId)
  if names.isEmpty || names.toList.eraseDups.length != names.size then
    throwError "Certificate audit requires a nonempty list of distinct names"
  return names

/-- Audit all declarations in each listed imported module and report every root separately.
    Names must be fully qualified. This command does not infer the intended statement. -/
elab "#certificate_audit " "modules" "[" mods:ident,+ "]" "roots" "[" goals:ident,+ "]" : command => do
  let scope ← namesOf mods.getElems
  let required ← namesOf goals.getElems
  let env ← getEnv
  let mut indices := #[]
  for modName in scope do
    let some idx := env.getModuleIdx? modName
      | throwError "Certificate audit requires an imported module {modName}"
    indices := indices.push idx
  let mut roots : Array Json := #[]
  for root in required do
    let some (.thmInfo _) := env.find? root
      | throwError "Certificate root must be an imported theorem {root}"
    let some idx := env.getModuleIdxFor? root
      | throwError "Cannot locate the module of {root}"
    unless indices.contains idx do
      throwError "Certificate root lies outside the audit scope {root}"
    let axioms ← inspectAxioms root
    roots := roots.push (Json.mkObj [("name", toJson root.toString),
      ("axioms", toJson (axioms.map (·.toString)))])
  let grouped := env.constants.fold (init := Array.replicate scope.size (#[] : Array Name))
    fun groups decl _ =>
      match env.getModuleIdxFor? decl with
      | none => groups
      | some idx =>
        let j := indices.idxOf idx
        if h : j < groups.size then groups.set j (groups[j].push decl) else groups
  let mut checked : Array Json := #[]
  for modName in scope, names in grouped do
    if names.isEmpty then
      throwError "Empty module in certificate audit {modName}"
    for decl in names do
      let _ ← inspectAxioms decl
    checked := checked.push (Json.mkObj [("name", toJson modName.toString),
      ("declarations", toJson names.size)])
  let report := Json.mkObj [("schema", toJson "certificate-audit/v1"),
    ("permitted", toJson (permitted.map (·.toString))),
    ("modules", toJson checked), ("roots", toJson roots)]
  logInfo m!"CERTIFICATE_AUDIT {report.compress}"

end CertificateAudit
