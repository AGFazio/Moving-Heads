# Code Review — xLights .xmodel Builder

Reference list for the xmodel-builder.html tool. Status: ✓ = done, ⏳ = pending, ⚠️ = needs more info.

## Real bugs

1. ✓ **Modal click-outside `{once:true}` bug.** Fixed — listener no longer self-removes.

2. ✓ **Color wheel data dropped when saving a custom preset.** Wheel now travels with the preset (`color_wheel` field). `applyPreset` restores wheel slots if the preset carries them.

3. ✓ **Generated `<modelGroup>` attributes unverified.** Resolved by removing the element. xLights's "include group" export option just bundles the group's child models (submodels + heads) into the file — it doesn't write a `<modelGroup>` element. xLights re-creates the group binding inside the project on import.

## UX wins

4. ✓ **Esc key to close modals.** Document-level keydown handler closes any `.modal-backdrop.show`.

5. ✓ **Visual "locked" indicator on preset-disabled fields.** "(from preset)" hint now appears next to Pan Direction and Tilt Range in preset mode.

6. ✓ **Show currently-loaded preset.** `applyPreset` syncs the dropdown to match the loaded built-in preset.

## Code quality (low priority)

7. ⏳ Inline `style="..."` everywhere — lift to CSS classes. *(Deferred: low payoff, many touch points.)*
8. ⏳ `SUBMODEL_DEFS` vs `SUBMODEL_ORDER` — consolidate. *(Deferred: structural refactor risk.)*
9. ✓ Dead CSS rules trimmed.
10. ⏳ `buildChannelListUI` rebuilds on every change. *(Deferred: fine at current scale.)*
11. ✓ XML well-formedness check before download (DOMParser + parsererror).
12. ✓ Consolidated `accent-color` into a single CSS rule.

## Accessibility

13. ✓ aria-label added on Pan Direction help button.
14. ✓ Modals now have `role="dialog"`, `aria-modal="true"`, and `aria-labelledby`.
15. ✓ Focus management: modal open moves focus into the dialog; close returns focus to the trigger; Esc handler keeps aria-hidden in sync.
