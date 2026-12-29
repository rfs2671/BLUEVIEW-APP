// English catalogue. Keys are grouped by NAMESPACE — one namespace per screen
// or component, so two surfaces can both own a `title` without colliding.
//
// Every string here was moved verbatim out of the component that used to own
// it. Nothing was reworded; migrating a component onto this layer must not
// change a single rendered character.

export default {
  // ── app/logbooks/review.jsx — 47 keys, was the local TRANSLATIONS map ──────
  review: {
    title: 'Check-In Review',
    subtitle: 'Workers needing a decision',
    selectProject: 'Select a project',
    noProjects: 'No projects assigned to you yet.',
    empty: 'Nothing to review',
    emptyHint: 'No flagged check-ins on this project.',
    loadError: 'Could not load flagged check-ins',
    // OFFLINE vs EMPTY. "Nothing to review" is a compliance claim — it must
    // only ever appear when the SERVER said the list is empty.
    offlineLoad: 'Not loaded — this device cannot reach the server. This is NOT a confirmation that there is nothing to review.',
    errorLoad: 'The flagged check-ins could not be read. Pull to refresh or try again.',
    offlineProjects: 'Your project list could not be loaded, so this screen has nothing to select. Reconnect and pull to refresh.',
    errorProjects: 'Your project list could not be read. Pull to refresh or try again.',
    // STILL TRUE, AND STILL USED — by handleAssign. A trade assignment has no
    // queue behind it, so offline it really does record nothing. Do not reuse
    // these two for the approve / send-home path, which now DOES save.
    offlineWrite: 'Offline — nothing recorded',
    offlineWriteHint: 'The decision was NOT saved. Reconnect and try again.',
    // The approve / send-home path, which is queued on this device and posted
    // when the connection returns. The copy must not read as "filed": the
    // decision is held here, and the record the DOB would read does not carry
    // it yet.
    queuedTitle: 'Saved on this device',
    queuedApproved: 'Approval saved — it will sync when you are back online.',
    queuedSentHome: 'Sent-home decision saved — it will sync when you are back online.',
    pendingSuffix: ' — saved on this device, will sync',
    // Two keys rather than one with "(s)". The site twin already pluralizes
    // this sentence properly and a CP reading "1 decision(s)" on a compliance
    // surface is being shown a template, not a sentence.
    pendingBannerOne: '1 decision saved on this device — it will sync automatically.',
    pendingBannerMany: '{n} decisions saved on this device — they will sync automatically.',
    expiredSst: 'Expired SST',
    expiredOn: 'expired',
    needsTrade: 'No trade assigned',
    needsTradeHint: 'This project had no trades set up when they checked in.',
    approve: 'Approve',
    sendHome: 'Send home',
    approved: 'Approved',
    sentHome: 'Sent home',
    by: 'by',
    reviewFailed: 'Could not record the decision',
    approvedToast: 'Worker approved to stay on site',
    sentHomeToast: 'Sent-home decision recorded',
    viewCard: 'Tap card to enlarge',
    noCard: 'No card image on file',
    // THE THIRD STATE. The card moved to R2 and is served as a short-lived
    // signed URL, which can fail where base64 could not — expired, offline,
    // object gone. <Image> fails SILENTLY, so without this the row would show
    // an empty box under a "tap to enlarge" hint, or fall through to
    // `noCard` — and "no card on file" is a different fact about a man from
    // "his card is on file and the picture did not arrive". On the screen
    // where an admin admits or refuses someone over an expired SST, those are
    // different decisions.
    cardUnreadable: 'Card on file — the image could not be loaded',
    checkedInAt: 'Checked in',
    refresh: 'Refresh',
    close: 'Close',
    assignTrade: 'Assign trade',
    chooseTrade: 'Choose a trade & company',
    assign: 'Assign',
    cancel: 'Cancel',
    assigned: 'Trade assigned',
    assignedToast: 'Trade assigned to this check-in',
    assignFailed: 'Could not assign the trade',
    noRoster: 'This project has no trades configured yet — an admin must add them first.',
    // Cert-review reason codes (backend stores the CODE; text lives here).
    unknownSst: 'Unverified SST',
    admit: 'Admit',
    admittedUnverified: 'Admitted — credential still unverified',
    unknownAdmitHint: 'Admitting records entry only — it does not verify the card. The credential stays flagged for review.',
    reason_CLASS_UNVERIFIED: 'Card class could not be read — verify the card',
    // DIFFERENT FROM CLASS_UNVERIFIED, and the difference is what the CP does
    // next. Unverified means nothing could be read off the card. This means
    // something WAS answered — by the worker, about his own card, on the gate's
    // manual-entry picker — so the CP is checking a claim rather than squinting
    // at an illegible field. It is stored, and it never clears itself.
    reason_CLASS_SELF_REPORTED: 'Card class was stated by the worker — check it against the card',
    reason_EXPIRY_IMPLAUSIBLE: 'Expiry date is implausible — re-scan or verify',
    reason_EXPIRY_UNPARSEABLE: 'Expiry date could not be read — verify the card',
    // DISTINCT FROM EXPIRY_UNPARSEABLE, and the CP's job differs. That one
    // means a value was read off the card and refused, and the row keeps it in
    // `expiration_raw_rejected` for him to correct from. This means NO expiry
    // reached the record at all -- there is nothing to correct and the answer
    // is a fresh look at the card. It is the word worker
    // 6a9576da611a543244a9ccac's row needed and did not have: his said null,
    // with `needs_review` false, so nobody was ever asked.
    reason_EXPIRY_MISSING: 'No expiry date on file for this card — scan or enter it',
    reason_EXPIRY_CONFLICT: 'Two scans disagree on the expiry — verify the card',
    reason_DUPLICATE_SST: 'Duplicate SST records — resolve to one',
    reason_CARD_NUMBER_FORMAT: 'Card number does not match the expected format — check the card and re-enter',
    reason_EXTRACTION_INCOMPLETE: 'Some details could not be read from the card — verify the card',
  },

  // ── src/components/LogbookLockBar.jsx — the finalize completeness gate ─────
  // The server rejects an incomplete finalize with a machine CODE only
  // (backend/server.py:14638-14645) because the convention here is that the
  // server names the condition and the CLIENT owns the wording. The `code_`
  // prefix mirrors review's `reason_` codes: the code is looked up
  // dynamically, so it must not be able to collide with a UI key in this
  // namespace. An unmapped code falls back to `genericError`, exactly as
  // BLOCK_LABELS does in backend/checkin.html:1508-1518. The server's English
  // `detail` is never rendered.
  finalize: {
    errorTitle: 'Could not finalize',
    genericError: 'This log could not be finalized. Please try again.',
    code_FINALIZE_EMPTY_LOG: 'This log is empty. Fill it in before finalizing — a finalized log can only be corrected by an amendment.',
    code_FINALIZE_MISSING_CP_SIGNATURE: 'This log is not signed. Sign it before finalizing — a finalized log can only be corrected by an amendment.',
    // The two codes the DRAIN mints itself (src/utils/draftSync.js). Every
    // other code_ here came off a server response; these name conditions only
    // the client can see, and they get real copy for the reason the note at
    // line 154 gives — an unmapped code falls through to genericError, which
    // says "could not be finalized. Please try again" about a log that was
    // filed perfectly well and merely was not locked.
    code_FREEZE_NEVER_APPLIED: 'This log is filed but NOT locked. Nothing else will lock it — press Finalize to close the record.',
    code_LOG_NOT_FILED: 'The server did not confirm this log. It is still saved on this device and will be sent again — do not retype it.',
    // Shown when a log frozen on THIS DEVICE was refused by the server on the
    // reconnect drain. Persistent, not a toast: the drain runs in the
    // background with no screen, so this is the next place the CP can see it.
    notLockedTitle: 'NOT LOCKED ON THE SERVER',
    notLockedHint: 'This log is frozen on this device only. It stays queued and will retry, but the server keeps refusing it until the problem above is fixed.',
    notLockedHintEditor: 'The server refused this log, so it is NOT locked. Your draft is still editable — fix the problem above and submit again.',
    // A FIFTH SOURCE, and the hint above is wrong for it in both halves. When
    // the drain skips a freeze it never owed a request for, the log is NOT
    // "frozen on this device only" — the draft was never finalized locally
    // either — and the server refused nothing, so "the server keeps refusing
    // it until the problem above is fixed" names a problem that does not
    // exist and a remedy that does nothing. Retrying is not the answer here;
    // one tap is.
    notLockedHintUnfrozen: 'Your words are saved on the server. Only the lock is missing, and no background sync will apply it — tap Finalize when the visit is finished.',
    // The submit-time gate on create/update (server.py create_logbook and
    // update_logbook). Same machine-code convention as the finalize codes
    // above: the server names the condition, the client owns the wording.
    code_SUBMIT_EMPTY_LOG: 'This log is empty. Fill it in before submitting.',
    code_SUBMIT_MISSING_CP_SIGNATURE: 'This log is not signed. Sign it before submitting.',
    // NAMES THE FIELD AND THE CONSEQUENCE. This value prints as the Competent
    // Person on the filed DOB record and on the emailed report, so "check the
    // name" is not enough — the CP has to know what the name is FOR before he
    // will treat a one-character entry as worth fixing.
    code_SUBMIT_INVALID_CP_NAME:
      'Enter the full name of the person signing. It prints on the filed record as the Competent Person.',
    // TWO REFUSALS, NOT ONE, and the difference is which tap fixes it.
    //
    // The server gate now asks whether the signature is AFFIRMED for this
    // document, not merely present. A CP looking at his own signature on the
    // screen and being told "this log is not signed" is being given the wrong
    // instruction: his credential IS there, the affirmation of THIS record is
    // what is missing, and the fix is Affirm rather than sign again. The pad
    // already draws this distinction — affirmationHintKey returns
    // submitNeedsAffirmation vs submitNeedsSignature for the same reason.
    //
    // SHIPPED BEFORE THE SERVER EMITS IT, deliberately. gateCopy() falls back
    // to genericError for a code it does not know, so a server switching
    // first would show "something went wrong" on every device that has not
    // fetched this bundle — and the device still writing the bad shape is
    // the one least likely to be current.
    code_SUBMIT_SIGNATURE_NOT_AFFIRMED: 'Your signature is on this log but not affirmed for it. Tap your signature to affirm, then submit. You do not need to sign again.',
    // A safety orientation may be CREATED without a trade — the gate check-in
    // writes one that way, and a worker at the turnstile is never blocked for
    // an admin's unfinished roster. It may not be SUBMITTED without one: the
    // record is entirely about what this man was oriented TO do on this site.
    // The server sends the worker's name alongside the code; the orientation
    // screen names him and offers the fix on his row, so this generic sentence
    // is the fallback for anywhere else the code surfaces (the reconnect drain
    // has no screen and no row to point at).
    code_SUBMIT_MISSING_TRADE: 'This worker has no trade assigned. Assign one before submitting the orientation.',
    // Items 4 to 7 of the superintendent log are empty most days, and "none to
    // report" on a compliance record is worth something ONLY because a named
    // person put their name to it. A blank carries no such statement, so the
    // log cannot be signed while one of them is merely untouched. The server
    // sends which items; the screen points at them, and this sentence is the
    // fallback for anywhere without a row to point at.
    code_SUBMIT_UNATTESTED_ITEMS: 'Some items have not been answered. Mark each one either with what you observed or as nothing to report, then sign.',
    // ── THE REFUSAL THAT NEVER REACHED HIM ──────────────────────────────────
    //
    // The server has raised NOT_THE_REGISTERED_SUPERINTENDENT since the filing
    // gate landed, with a message naming the registered man and a
    // `registered_name` field beside it. There was no copy for the code, so
    // gateCopy fell through to genericError — "That could not be recorded just
    // now. Your entry is kept — try again." — which tells a superintendent to
    // RETRY a refusal that can never succeed, names nobody, and offers no
    // remedy. On 588 Thomas that is 8 of the 9 accounts that can see the tile,
    // and they meet it at the moment they press Submit, at the end of a day,
    // on a log BC 3301.13.13 requires completed before they leave the site.
    //
    // NO "TRY AGAIN" IN EITHER SENTENCE. This is a judgement about WHO the
    // signer is. Nothing he does on this screen changes it; what he needs is
    // the name of the man who signs, so he can hand the log over.
    //
    // TWO KEYS, AND THE SPLIT IS LOAD-BEARING. The name lives on the ERROR
    // DETAIL, which exists only where the response does. LogbookLockBar
    // renders this same namespace from a code STORED by recordFinalizeError —
    // code only, no detail — so a single `{name}` sentence would paint a
    // literal "{name}" onto that banner. The base key below is nameless and
    // safe for every renderer; `_NAMED` carries the slot and is reached only
    // from a call site holding the detail (src/utils/csRefusalCopy.js).
    code_NOT_THE_REGISTERED_SUPERINTENDENT:
      "This is the construction superintendent's own log under BC 3301.13.13. "
      + 'It is signed by the superintendent this project registered — ask the '
      + 'office who that is, and hand the log to him.',
    code_NOT_THE_REGISTERED_SUPERINTENDENT_NAMED:
      "This is the construction superintendent's own log under BC 3301.13.13. "
      + '{name} is registered on this project and is the person who signs it.',
    // Raised for the two records that ARE a list of rows — the certification
    // register and the sign-in sheet — when every row is one the PDF renderer
    // would refuse to print. The document would come out blank. Not a
    // completeness rule: it says the record contains nothing at all, which is
    // the one thing that is true of it regardless of which form it is.
    code_SUBMIT_NO_CONTENT: 'Every row on this log is empty, so there is nothing to file. Fill in at least one before submitting.',
    // ── A DATE THAT IS NOT A DATE, AND THE RECORD THAT KEPT IT ──────────────
    //
    // The field used to hand the log '' for anything that was not yet a real
    // day, so a CP who typed 13/45/2029 or stopped at 07/2 filed a date that
    // reads as never recorded. It now keeps what he typed, and the SUBMIT is
    // refused instead — which only helps if the sentence says which date and
    // what it currently says.
    //
    // TWO KEYS, the split csRefusalCopy established. LogbookLockBar renders
    // this namespace from a code STORED by recordFinalizeError, with no detail
    // beside it, so the base sentence must hold no slot — a '{field}' would be
    // painted at him literally. The `_FIELD` variant is reached only from a
    // call site holding the detail (src/utils/logbookDateGate.js).
    //
    // `_FIELD`, NOT `_NAMED`, AND THAT SUFFIX IS LOAD-BEARING. csRefusalCopy
    // reads `code_X_NAMED` for ANY code the moment a refusal carries a
    // `registered_name`, so a `_NAMED` key here would be served for a
    // superintendent refusal that happens to travel with a name — a sentence
    // about a date, over a refusal about who may file. csRefusalCopy.test.cjs
    // caught exactly that.
    //
    // NO "TRY AGAIN" IN EITHER. Retrying files the same value; one correction
    // on one field is the whole remedy, and the date format is named because
    // that is the thing he has to type.
    code_SUBMIT_INVALID_DATE:
      'A date on this log is not a real date. Open the marked step, fix the '
      + 'date shown under the field — or clear it — then submit again.',
    code_SUBMIT_INVALID_DATE_FIELD:
      '{field} holds "{value}", which is not a date. Enter it as MM/DD/YYYY, '
      + 'or clear the field, then submit again.',
    // The superintendent's log, 2026-10-10. Slot-free for the same reason as
    // the date code above: LogbookLockBar renders it from a stored code alone.
    code_SUBMIT_DEPARTURE_BEFORE_ARRIVAL:
      'Your departure time is earlier than your arrival time. Correct the '
      + 'times on step 1, or tick "I left after midnight" if you did, then '
      + 'submit again.',
    // The PRE-FLIGHT's title. "Could not finalize" is the right words for a
    // refusal that came back from the server; this one is the device stopping
    // him before the round trip — including offline, where there is no round
    // trip to be refused by — so it names the thing to look at instead.
    invalidDateTitle: 'Check the date',
    // A FILED LOG, NOT A LOCKED ONE — 409, not the 423 above. An end-of-day log
    // is submitted but not frozen until the overnight sweep, and in that window
    // both update_logbook and create_logbook refuse a write to its `data`.
    //
    // SHIPPED LATE. The server has emitted this code since #214 and there was
    // no copy for it, so gateCopy fell through to genericError — "could not be
    // finalized, please try again" — which tells the CP to retry a write the
    // server will refuse every time, and says nothing about the one action that
    // does work. The code is now reachable from the create path too, which is
    // how the gap surfaced.
    code_FILED_LOG_DATA_IMMUTABLE: 'This day is already filed. It cannot be written over — open the filed log and create an amendment to correct it.',
    // The save came from a copy that left the signature out, and the server
    // could not find it to put it back. NO "try again": the same copy is
    // refused every time. Opening the log with a signal gets a fresh one.
    code_LIGHT_COPY_NOT_SAVED: 'This was not saved, because the worker\'s signature could not be found. Open this log again when you have a signal, and check his signature.',
    // Raised by the reconnect DRAIN, not by a screen — a pre-shift draft
    // written before the injury/PPE gate shipped replays with both answers
    // null, and no client gate can reach that path. It names the fix rather
    // than the failure: the CP is reading this on a banner, away from the
    // form, and "something went wrong" gives him nothing to do.
    code_SUBMIT_INCOMPLETE_WORKER_ANSWERS: 'Answer injury and PPE for every worker, then resubmit.',
    // ── THE LOCAL SAVE FAILED AND THE PUSH DID NOT LAND ─────────────────────
    // Every other failure on this screen leaves the log somewhere: refused by
    // the server but still in the draft, or offline but queued for the drain.
    // This one leaves it nowhere. `writeDraft` returns false rather than
    // throwing, so a full or broken store used to pass silently, the key was
    // queued anyway, and the CP was told a signed log existed that the drain
    // would later find empty or stale.
    //
    // The copy says the three things he cannot see: nothing was filed, nothing
    // is queued, and what he typed is still on the screen in front of him — so
    // he does not navigate away and lose it while looking for the fix.
    localSaveFailedTitle: 'Not saved — nothing was filed',
    localSaveFailed: 'This device could not store the log, and it did not reach the server either. Nothing was filed and nothing is queued to retry. Your entries are still on this screen. Free up space on the device, then submit again.',
    // Shown under a Submit button disabled because no signature is on file. A
    // CP sets his signature by signing on the log itself — there is no separate
    // profile screen for it (nothing under app/settings or app/profile writes
    // cp_signature) — so the copy points at the pad directly above the button.
    submitNeedsSignature: 'Sign above to submit. Your signature is saved for next time.',
    // A DIFFERENT SENTENCE, because it is a different fix. The signature above
    // is his and it is on screen — what is missing is his affirmation that it
    // applies to THIS document, which is the one thing that cannot be inherited
    // from a previous log. Telling a man with a signature on screen that he has
    // no signature is how he learns to ignore the hint.
    submitNeedsAffirmation: 'Tap your signature above to affirm it for this log. An inherited signature cannot be reused.',
    submitSignatureLoading: 'Loading your saved signature...',
    // A queued draft the server REFUSED on the reconnect drain. Distinct from
    // notLocked* above: nothing was created, so nothing is frozen anywhere —
    // the work is still on this device and still editable.
    notPushedTitle: 'NOT SAVED TO THE SERVER',
    notPushedHint: 'The server refused this log, so it was NOT saved and is NOT locked. Your work is still on this device and still editable — fix the problem above and submit again.',
    // ── THE LOCAL STORE FAILED ────────────────────────────────────────────
    // A THIRD TRUTH, and the two above are both wrong for it.
    //
    // notLockedHint promises a queued retry. notPushedHint promises the work
    // is still on the device. When the local write itself failed, neither is
    // true: nothing is queued, because queuing a key whose draft does not
    // hold this content is how the drain files stale content; and nothing is
    // on the device, because that is the failure. The only copy is the one on
    // screen, and the whole point of saying so is to stop him navigating away
    // from it.
    //
    // A BANNER, NOT A TOAST. He signs and walks — to the next floor, to his
    // truck — and a message that removed itself four seconds later is the same
    // as no message. Same reasoning that made the drain's refusal durable.
    notSavedLocalTitle: 'NOT SAVED ON THIS DEVICE',
    notSavedLocalHint: 'Nothing is queued and nothing will retry. Your entries are still on this screen and nowhere else — do not close this log until you have saved it. Free up space on the device, then submit again.',
    code_LOCAL_SAVE_FAILED: 'This device could not store the log, and it did not reach the server either.',
    // ── THE OTHER REASON, AND IT IS NOT THE SAME PROBLEM ──────────────────
    // He is signing a legal record. A phone holding data the server does not
    // is exactly what he needs to know before he attests to it — so this
    // fires on the ordinary offline path too, where the local write SUCCEEDED
    // and only the push did not land.
    //
    // ONE BANNER, TWO WORDINGS. "Your last change is not saved on this device"
    // and "your work is on this device but not on the server" are different
    // problems with different fixes: the first means do not close the log, the
    // second means do not assume anyone else can see it yet. Telling him WHICH
    // one he has is the whole point of putting it on screen.
    notOnServerTitle: 'ON THIS DEVICE ONLY',
    notOnServerHint: 'This log is saved here and is queued to upload. Nobody else can see it and no inspector can be shown it until it syncs — reconnect when you can. Your work is safe on this device in the meantime.',
    code_NOT_ON_SERVER: 'Saved on this device, but it has not reached the server.',
    // ── THE SAME FAILURE, ONE STEP EARLIER ────────────────────────────────
    // Shown at the SUBMIT GATE, beside the reasons a submit is blocked, when a
    // background autosave has failed. Not a toast: a CP saving every few
    // seconds does not need a message each time, and one that fires constantly
    // is one he stops seeing — which is worse than silence.
    //
    // It does NOT disable Submit. A broken local store does not stop the log
    // reaching the server, and blocking the submit would turn a storage fault
    // into an inability to file at all. It warns; it does not gate.
    autosaveFailedWarning: 'This device is not saving your draft. Your entries are only on this screen — submit now, and do not close the log until it is filed.',
  },

  // ── app/logbooks/daily_jobsite.jsx — the activity photo cap ────────────────
  // The cap is 10 photos PER SUBCONTRACTOR, counted across every activity row
  // that names that sub — not per row. `{n}` is substituted from the single
  // MAX_PHOTOS_PER_SUBCONTRACTOR constant so the sentence can never claim a
  // number other than the one being enforced (it claimed 5 while enforcing 5
  // per row, which for a sub with three rows was 15).
  dailyJobsite: {
    photoCapTitle: 'Limit Reached',
    photoCapBody: 'Maximum {n} photos per subcontractor',
    photoCapRowHint: 'Photo limit reached for this subcontractor',
    // A capture is copied out of the OS cache into documentDirectory before it
    // is recorded, because the cache can be evicted. That copy used to fail
    // SILENTLY and hand back the cache path, so the draft recorded a photo the
    // app did not own and the CP was never told. It is now reported, and the
    // photo is not recorded at all — the wording says both halves: it was not
    // kept, and the fix is to take it again. It never blocks the log.
    photoNotSavedTitle: 'Photo Not Saved',
    photoNotSavedBody: 'This device could not store the photo, so it was not kept. Please take it again.',

    // ── U5 scaffolding for the U1 stepper ────────────────────────────────
    // Every user-facing string the Daily Jobsite Log needs, routed here BEFORE
    // the stepper is built so U1 consumes the layer instead of hardcoding and
    // being retrofitted. The screen on main still carries these as literals;
    // it is replaced wholesale by U1, so it was deliberately NOT churned.
    //
    // DELIBERATELY ABSENT: the DOB form number ("NYC DOB 3301-02"). It is an
    // identifier, not prose — identical in every language — and this catalogue
    // forbids an ES value equal to its EN one, correctly. U1 renders it from a
    // module constant, not from here.
    screenTitle: 'Daily Jobsite Log',

    sectionProject: 'Project Information',
    sectionActivities: 'Activity Details',
    sectionEquipment: 'Equipment on Site',
    sectionInspected: 'Daily inspections',
    sectionObservations: 'Safety Observations / Violations',
    sectionVisitors: 'Visitors / Deliveries / Inspections',
    sectionSignOff: 'Competent Person Sign-Off',

    fieldAddress: 'Address',
    fieldWeather: 'Weather',
    fieldGeneralDescription: "General Description of Today's Activities",
    colCompany: 'COMPANY',
    colWorkDescription: 'WORK DESCRIPTION',
    colWorkLocations: 'WORK LOCATIONS',

    // `phCompany` went with the add-a-crew modal, the only field that asked the
    // CP to type a company name on this log. Every crew now comes from the gate
    // or from what was already stored.
    phWorkPerformed: 'Work performed...',
    phWorkLocations: 'Floors, areas...',
    phGeneralDescription: 'Describe the main work performed today...',
    phObservation: 'Describe observation...',
    phResponsibleParty: 'Responsible party',
    phRemedy: 'Remedy / corrective action',
    phVisitors: 'Record any visitors or deliveries...',

    photoTake: 'Take Photo',
    photoGallery: 'Gallery',
    photoLabel: 'Photo',
    pendingAssignment: 'Pending assignment',
    autoPopulatedHint: 'Auto-populated from check-ins. Edit as needed.',

    permissionDeniedTitle: 'Permission Denied',
    permissionDeniedBody: 'Camera roll access is required to upload photos',
    cameraErrorTitle: 'Camera Error',
    cameraErrorBody: 'Could not open camera. Check permissions in device settings.',

    draftSavedTitle: 'Draft Saved',
    saveFailedTitle: 'Could not save log',
    signatureRequiredTitle: 'Signature required',
    signatureRequiredBody: 'Sign the log before submitting — this is a signed record.',
    submittedTitle: 'Submitted & Signed',
    submittedOfflineBody: 'Signed and locked on this device. It will sync when you are back online.',

    // ── U4: the activity chips ───────────────────────────────────────────
    // The ranker ORDERS chips; it never pre-selects and never blocks. When a
    // project has no structural system set the app says so rather than letting
    // the CP assume it knows — `structuralSystemUnknown` is that sentence.
    chipsSuggested: 'Suggested from yesterday',
    chipsAlwaysAvailable: 'Always available',
    chipsCatalog: 'All activities',
    chipsSearchPlaceholder: 'Search all work — sheetrock, taping, paint…',
    // MORE WORK, ANY TRADE: one company frames, hangs sheetrock, tapes and
    // paints, and its roster may list only one of those (operator,
    // 2026-11-18). This namespace is English-only by rule (EN_ONLY_NAMESPACES
    // in i18n.test.cjs -- a logbook is an English record), so the two
    // controls a Spanish-speaking CP must find carry both languages in the
    // one string. The record they write is the English chip label.
    chipsMoreWork: 'More work / Más trabajos',
    chipsMoreWorkPick: 'Which trade? / ¿Qué oficio?',
    chipsSearchNone: 'Nothing matches — use Other and type it.',
    // Shown when a crew's four come from its TRADE rather than from the
    // sequence. Most trades' activities carry no edges in the graph, so a
    // crew with a real prior can still get no sequenced chips — and
    // presenting a declaration-ordered list as though yesterday informed it
    // would claim a ranking that does not exist.
    // "Other" is not a pass/fail item — it names nothing, so the CP names
    // what he inspected and the note IS the record.
    phInspectionOther: 'What else did you inspect?',
    chipsFromTrade: 'This trade’s work — not ranked off yesterday.',
    chipsWhy: 'Ranked from where this crew left off:',
    chipsRemembered: 'Used on this project',
    chipOther: 'Other',
    chipOtherPrompt: 'What was the activity?',
    structuralSystemUnknown: 'Structural system not set for this project, so both concrete and CFS activities are shown.',
    chipsNoPriorDay: 'No earlier log to suggest from, so these are the project-start activities.',
    // THE READ FAILED, so the screen cannot say whether this day is filed.
    // It says that, and refuses to offer a blank form — re-entering a day that
    // is already on the server is how a filed log gets written over.
    // failureDetail() supplies the second half (offline / 404 / 403 / 500),
    // so this string never guesses at the cause.
    logUnavailableTitle: "Today's log could not be loaded",
    logUnavailableBody: 'This device could not read the log for this day, so it cannot show you what is in it. It may already be filed — do not fill the day in again from here.',
    logUnavailableRetry: 'Try again',

    // ── U1: the stepper ──────────────────────────────────────────────────
    // Read by a Competent Person who is older, not technical, outdoors,
    // gloved and one-handed. No screen may need more than twelve words read
    // to know what to do, so these are short sentences, not instructions.
    stepOf: 'Step {n} of {m}',
    back: 'Back',
    next: 'Next',
    cancel: 'Cancel',
    save: 'Save',

    // FOUR TITLES, NOT FIVE. "What was on site" — the roster confirmation —
    // was removed by ruling and the rest moved up one. The new first title
    // names BOTH halves of that step on purpose: equipment came across from the
    // removed step, and "What each crew did" would not cover a hoist.
    step1Title: 'Crews and equipment',
    step2Title: 'Safety observations',
    step3Title: 'Daily inspections walked',
    step4Title: 'Review and sign',

    // Step 3 — the nine items, walked. A tick could only say the CP LOOKED;
    // on a filed 3301-02 that reads as "this is fine", with no way to say
    // otherwise. Pass, fail, or not walked — and a fail says what failed.
    // The progress pips carry a third state and colour alone is a weak
    // signal outdoors, so the row says it out loud to a screen reader.
    stepsIncomplete: 'Steps {steps} are started but not finished.',
    stepsAllComplete: 'Every step you have been through is complete.',
    // Nothing ticked is NOT the same as nothing on site. Matches
    // logbookView.fNotRecorded and the server's NOT_RECORDED.
    notRecorded: '— Not recorded',
    inspectionsHint: 'Tap Pass or Fail for each. Leave an item blank if you did not walk it.',
    inspectionPass: 'Pass',
    inspectionFail: 'Fail',
    inspectionNoteRequired: 'What failed?',
    phInspectionNote: 'What you found, and where',
    inspectionNoteMissing: 'A failed inspection has to say what failed.',
    inspectionLegacyTicked: 'Ticked on an earlier version of this form, which recorded no result.',
    reviewInspectionsNone: 'None walked',
    reviewInspectionsNotWalked: 'Not inspected',
    reviewInspectionsPassed: 'Passed',

    // Step 1 — the crew cards. `fromGate` is unreferenced: the badge that used
    // it was on the removed roster step, and the card here uses `gateLocked`.
    // "Locked" has to read as PROVENANCE, not as a refusal. The CP is not
    // being denied an edit; the app is telling him where the number came from
    // and that it already matches the check-in record.
    fromGate: 'From gate check-in',
    gateLocked: 'Recorded at the gate',
    // THE HEADCOUNT THE CP CAN CORRECT. Editable on a gate row and a
    // hand-added one; when it stands over a gate count, what the turnstile
    // said stays on screen beside it rather than disappearing as he types.
    headcountLabel: 'Workers on site',
    headcountPlaceholder: '—',
    headcountGateWas: 'Gate recorded {n}',

    // ── REMOVING A CREW CARD ────────────────────────────────────────────────
    // The dialog STATES THE CONSEQUENCE. The duplicate #244 creates has the
    // description on one row and the men on the other, so deleting the
    // described one leaves a crew with workers and no work recorded — which
    // re-disables Next. A bland "are you sure" means he taps through and finds
    // that out two steps later at a control that will not advance.
    deleteCrew: 'Remove this crew',
    deleteCrewTitle: 'Remove {crew}?',
    // No description on the row: nothing is stranded, so say only what is true.
    deleteCrewPlain: 'This card will be removed from the log.',
    // Described, and a sibling is left holding the men.
    deleteCrewStrands: 'This card has a work description. Deleting it leaves {crew} {n} with no work recorded — you will need to describe their work on the other card.',
    // Described, with nothing to inherit it.
    deleteCrewLosesWork: 'This card has a work description. Deleting it removes what you wrote, and it will not appear on the filed log.',
    // Deleting everything does not empty the log.
    deleteCrewLastRow: 'This is the only crew on the log. Removing it does not empty the day — crews that came through the gate are read again the next time this log is opened.',
    deleteCrewConfirm: 'Remove',
    deleteCrewCancel: 'Keep it',
    // WHY A GATE CARD HAS NO REMOVE. Stated on screen rather than the control
    // being silently absent, so the CP is not left looking for it.
    deleteCrewRefused: 'Recorded at the gate and cannot be removed — these men tapped in. If nobody from this crew worked today, set the count to 0.',
    crewsOnSite: 'Crews on site',
    // `addCrew` / `addCrewTitle` — "Add a crew the gate missed" and its modal —
    // were removed by ruling. That was the only path in the app that created a
    // crew row from nothing; `noCrews`, the empty-list line on the step that
    // held it, went with it.
    // NO CORRECTION AFFORDANCE. Assigning a company or trade does not belong on
    // the daily log: a worker sets his own at check-in, and a CP who has to fix
    // one does it during safety orientation. The three `correctCompany*` keys
    // were removed with the flow. `correctedFrom` stays — company_gate is still
    // recorded as gate provenance and is still shown when it differs.
    correctedFrom: 'Gate recorded',
    // `unboundCrew` / `unboundCrewHint` — "Not on the project roster … saved
    // and flagged for an admin" — were rendered ONLY on the removed step's
    // crew rows, so the copy went with them. A crew off the roster is still
    // saved and still flagged server-side; the CP is simply no longer told.
    noCrewWorker: 'No crew assigned',
    // A man who came through the gate with no company. He is PRESENT — the log
    // must show he was here — but an activity row represents a COMPANY's work,
    // so he gets no card on Step 1. The copy has to say both halves, and must
    // not read as an error: it is an admin gap, not something he did wrong, and
    // it never blocks the CP.
    //
    // `unassignedHint`, the sentence explaining WHY there is nothing to fill in
    // for him, was rendered only on the removed step's rows and went with them.
    // The title survives on the review step, where he is still listed by name.
    unassignedTitle: 'On site, no company assigned',
    // A CREW WITH NOBODY ON IT. Stated, never silent: the log has quietly
    // stopped asking this crew for an activity and a location, and a CP who
    // sees one card asking and another not asking, with no reason given,
    // learns to distrust the screen.
    //
    // THE COPY PROMISES NOTHING HE CANNOT DO. There is no headcount edit and
    // no crew delete on this screen, so it says what is true and what will be
    // filed — it does not tell him to "set a headcount" against a field that
    // does not exist.
    emptyCrewTitle: 'No workers recorded',
    emptyCrewHint: 'Nobody was recorded on site for this crew, so the log does not ask what they did. It stays on the record with a count of 0.',
    // "ON THE PREVIOUS STEP" WAS TRUE AND IS NOT. This sentence sits on the
    // first step now, and it pointed at the roster step that used to precede
    // it. It names the review step instead, which is where he is still listed —
    // a sentence that sends a CP to a screen that no longer exists is worse
    // than one that says nothing.
    unassignedNoCard_one: '1 worker on site has no company assigned, so he has no work card here. He stays on the record and is listed on the review step.',
    unassignedNoCard_other: '{n} workers on site have no company assigned, so they have no work cards here. They stay on the record and are listed on the review step.',
    workers_one: '1 worker',
    workers_other: '{n} workers',
    // `checkInTimeUnknown` stood in for a missing check-in time on the removed
    // step's dense rows. The crew card omits the time when there is none, so
    // there is nothing left for it to label.
    checkedInAt: 'Checked in {time}',

    // THE ROSTER-INTEGRITY WARNINGS ARE GONE, AND THIS IS A REMOVAL, NOT A
    // TIDY-UP. `rosterPartial*` said the server could not confirm the full
    // list; `rosterCollapsed*` said two same-name workers at one company may
    // have been counted once, so the headcount could be short by N. They were
    // the ONLY place this product said either thing — the OSHA log reads the
    // same already-collapsed list and says nothing at all — and the four keys
    // went with the banners they were written for, by ruling.

    // Step 1 — activity, location, then the camera.
    activityQuestion: 'What did this crew do?',
    // THE SECOND BAND'S OWN QUESTION. The first asks about THIS CREW's work;
    // this asks about the SITE. Deliberately not "More activities" or "Other" —
    // both would read as a continuation of the first list, which is exactly the
    // confusion that made a working four-slot cap look broken for four rounds.
    siteActivityQuestion: 'Anything else on site today?',
    locationQuestion: 'Where on site?',
    locationOther: 'Somewhere else',
    locationOtherPrompt: 'Where was the work?',
    // NOBODY HAS ENTERED THIS BUILDING'S LEVELS, so the four chips above are a
    // default list and not this job's floors. Said out loud because a CP
    // picking "2nd Floor" from a guessed list is recording a location in a
    // legal document, and because the remedy is one he can carry out himself:
    // typing the real level under "Somewhere else" makes it a chip for
    // everyone on the project tomorrow.
    locationsAreDefault: "These are the usual levels — nobody has entered this building's yet. Type the real one under “Somewhere else” and it stays on the list.",
    // The camera is unreachable until crew, activity and location are set, so
    // that every photo carries all three before the shutter fires. The reason
    // is stated rather than the button just being absent.
    cameraLockedHint: 'Choose the activity and location first — every photo is labelled with them.',
    photoTaggedWith: 'Photos will be labelled:',

    // ── A PHOTOGRAPH MAY BE ADDED TO A FILED LOG — AND NOT FROM HERE ─────
    // Seven keys stood here — photoAppendTitle/Body/Add/LegacyRow/FailedTitle/
    // FailedBody and photoAddedAfterFiling — for an inline camera panel this
    // screen rendered over its own read-only form.
    //
    // THE PANEL IS GONE AND SO ARE THEY. A filed log no longer renders as a
    // disabled form at all, and adding a photograph is its own screen
    // (app/logbooks/photos.jsx). Its copy, and the filed view's, live in
    // en.logbookPhotos — ONE catalogue, because two catalogues for one
    // affordance is how a legacy crew row comes to be described one way here
    // and another way there.
    photosCount_one: '1 photo',
    photosCount_other: '{n} photos',

    // Step 2 — an observation is not savable without a corrective action.
    addObservation: 'Add an observation',
    removeObservation: 'Remove this observation',
    noObservations: 'No safety observations today.',
    observationWho: 'Who is responsible?',
    observationWhoHint: 'Pick a crew that was on site.',
    observationRemedyRequired: 'What was done about it?',
    observationRemedyMissing: 'Add what was done about it before saving.',
    correctedImmediately: 'Fixed on the spot',

    // Weather is fetched, never typed. When the fetch fails the log must SAY
    // so — a blank weather field on a signed record cannot be told apart from
    // a question nobody asked, and with the manual chips gone the CP has no
    // way to fill it in himself.
    // The general description is DRAFTED from the trades of the chips the CP
    // tapped, and he edits it before signing. The copy has to make both halves
    // plain: the app wrote a first line, and it is his to change.
    descriptionDrafted: 'Drafted from the activities you chose. Edit it if it is not right — you are signing this.',
    descriptionEmpty: 'No activities were chosen, so this is blank. Write it yourself if there is anything to record.',

    weatherAutoNote: 'Recorded automatically from the weather service.',
    // ONE SENTENCE LEFT, AND IT IS STILL SHOWN. The fetch-failure BANNER was
    // removed with the step it sat on, and the two sentences that gave the
    // reason — `weatherUnavailableBody` (the service did not answer) and
    // `weatherUnavailableOffline` (this device could not reach it) — went with
    // it. The TITLE stays because the review step falls back to it in place of
    // the value, so a CP whose fetch failed is still told before he signs. What
    // he loses is WHICH of the two failures it was.
    weatherUnavailableTitle: 'Weather could not be retrieved',

    // Step 4 — the record read back before it is signed.
    reviewHeading: 'Check this is right',
    reviewNothingYet: 'Nothing recorded',
    submitAndSign: 'Sign and close the day',
    signingClosesDay: 'Signing locks this log. Corrections then need an amendment.',
    // SIGN ONCE, FREEZE AT END OF DAY. He signs and the log stays open
    // for the rest of the day; the 3am sweep closes it. Saying so is the
    // point: a CP told only "filed" would not add the afternoon's photos.
    signedStaysOpen: 'Signed. This log stays open for the rest of the day — add photos or injuries as they happen. It closes overnight.',
    // A crew on site whose work nobody described. stepComplete(2) has held this
    // rule all along and only marked with it; the filed §3301.2 log is where
    // the gap shows.
    crewWorkMissingTitle: 'A crew is missing its work',
    // POSITION AND TOTAL, so he can find the card instead of hunting.
    // The day's description, empty at the moment of signing. He is attesting
    // to that sentence, so the app drafts it when he arrives at review and will
    // not file it unread — and will not file a blank either.
    descriptionRequiredTitle: 'The day needs a description',
    descriptionRequiredHint: 'Add a short description of the day above before signing. It is the first thing the report says.',
    crewNofM: 'Crew {n} of {m}',
    crewMissing_activity: 'has no activity',
    crewMissing_location: 'has no location',
    crewMissingJoin: ' and ',
    savedAutomatically: 'Saved automatically',
  },

  // ── app/logbooks/fall_protection.jsx — the strap log, 2 steps ─────────────
  //
  // EN-ONLY, like every other logbook namespace. See EN_ONLY_NAMESPACES.
  //
  // `standardNotice` IS THE POINT OF THIS BLOCK. OSHA 1926.502(d)(21) mandates
  // the INSPECTION and not a written record of it; the documented inspection
  // comes from ANSI Z359, an industry consensus standard. The same sentence is
  // printed by both PDF renderers from FALL_PROTECTION_NOTICE in
  // backend/server.py — one wording, three surfaces, so the app cannot say two
  // different things about what this log is. If one changes the other changes
  // with it, and fallProtectionModel.test.cjs asserts they still agree.
  fallProtection: {
    screenTitle: 'Fall Protection',
    screenSub: 'Equipment Inspection Log',

    stepOf: 'Step {n} of {m}',
    step1Title: 'Equipment inspected',
    step2Title: 'Check this before you sign',

    registerHint: 'One row per piece of equipment. Workers come from the gate — add a row for anyone the gate did not see.',
    rowOf: 'Row {n} of {m}',
    removeRow: 'Remove this row',
    addRow: 'Add equipment',

    colWorker: 'Worker',
    colCompany: 'Company',
    colEquipment: 'Equipment',
    colEquipmentId: 'ID / serial',
    colMfgDate: 'Manufacture date',
    colResult: 'Inspection result',
    colImpact: 'Impact loaded since last use?',
    colDefect: 'Defect found',
    colAction: 'Action taken',
    colAnchor: 'Anchor point',
    colPhoto: 'Photo (optional)',
    colPhotoRequired: 'Photo (required)',

    phWorker: 'Worker name',
    phCompany: 'Company',
    phEquipmentId: "The manufacturer's marking",
    phDefect: 'What is wrong with it',
    phAction: 'What was done about it',
    phAnchor: 'Where it was anchored',

    yes: 'Yes',
    no: 'No',

    takePhoto: 'Take a photo',
    choosePhoto: 'Choose a photo',
    removePhoto: 'Remove this photo',
    photoPermTitle: 'Permission needed',
    photoPermBody: 'Allow camera and photo access to attach a photo to this row.',
    photoFailedTitle: 'Photo not added',
    photoFailedBody: 'Nothing was attached. Try again.',

    // The row has stopped claiming to know who this is.
    unlinkedNote: 'Not linked to a gate check-in. This row records the name as typed.',

    // 1926.502(d)(19) — mandatory removal. Said, never done for him.
    impactWarning: 'Impact-loaded equipment must be removed from service (OSHA 1926.502(d)(19)). Record it as Removed from service, or change the impact answer.',
    impactWarningTitle: 'Impact-loaded equipment still in service',
    impactWarningBody: 'These rows record impact loading without removing the equipment from service: {rows}. Fix them before you sign, or the record contradicts 1926.502(d)(19).',

    // Fail / Removed needs a defect, an action and a photo.
    missing_defect: 'defect',
    missing_action: 'action taken',
    missing_photo: 'photo',
    adverseIncompleteTitle: 'A failed inspection needs the detail',
    adverseIncompleteBody: 'Fail and Removed from service each need a defect, an action and a photo. Missing on {rows}.',

    // Rows that will be dropped at filing, named before they go.
    reasonUnnamed: 'no worker named',
    reasonNoResult: 'no inspection result',
    notFiledTitle: 'Some rows will not be filed',
    notFiledBody: 'These rows will not be filed: {rows}. Complete them, or delete the row.',

    nothingToFileTitle: 'Nothing to file',
    nothingToFileBody: 'No row records an inspection yet. Record a result before signing.',

    reviewRows: 'Inspections recorded',
    reviewNothingYet: 'Nothing recorded yet',
    rowsCount_one: '{n} inspection',
    rowsCount_other: '{n} inspections',

    standardNotice: 'OSHA 1926.502(d)(21) requires that this equipment be inspected before each use. It does not require a written record of each inspection. This log follows ANSI Z359, an industry consensus standard, and is not a DOB or OSHA filing.',

    next: 'Next',
    submitAndSign: 'Sign and file',
    savedAutomatically: 'Saved automatically as you go.',

    signatureRequiredTitle: 'Signature required',
    signatureRequiredBody: 'Sign the log before filing it.',
    submittedTitle: 'Filed',
    submittedBody: 'The fall protection log is filed and frozen.',
    submittedOfflineBody: 'Saved on this device. It will sync when you are back online.',
    saveFailedTitle: 'Could not save',
  },

  // ── app/logbooks/osha_log.jsx — the certification register, 2 steps ────────
  //
  // EN-ONLY, like every other logbook namespace: this is a legal record filed
  // with the DOB and a DOB inspector reads English. See EN_ONLY_NAMESPACES in
  // src/i18n/i18n.test.cjs, where adding a namespace is a deliberate decision.
  //
  // DELIBERATELY ABSENT: the certification NAMES (OSHA 10, SST, Flagman…).
  // They are identifiers on a physical card, identical in every language, and
  // this catalogue forbids an ES value equal to its EN one — correctly. They
  // live in oshaLogModel.CERT_TYPES.
  oshaLog: {
    screenTitle: 'OSHA Log Book',
    screenSub: 'Worker Certifications Register',

    stepOf: 'Step {n} of {m}',
    step1Title: 'Certifications',
    step2Title: 'Review and sign',

    // Step 1 — the register.
    registerHint: 'Built from the workers who checked in today. Correct anything the gate got wrong, and add anyone it missed.',
    noEntries: 'No workers checked in for this date. Add a row for anyone on site.',
    addEntry: 'Add a worker',
    removeEntry: 'Remove this row',
    entryOf: 'Worker {n} of {m}',

    colWorker: 'Worker',
    colCompany: 'Company',
    colCert: 'Certification',
    colCard: 'Card number',
    colExpiration: 'Expires',

    phWorker: 'Name',
    phCompany: 'Company',
    phCert: 'Tap to choose',
    phCard: 'Card number',
    phExpiration: 'MM/DD/YYYY',

    certPickTitle: 'Which certification?',
    signedOnFile: 'Signature on file',
    signedMark: 'Mark signature on file',

    // Two rows for one man are his two CARDS. Said out loud because a CP who
    // reads them as a duplicate types a different worker's name over one —
    // which is how a certification came to be filed against the wrong worker
    // record on a signed register.
    sameWorkerNote: 'Same worker as another row — one row per certification, not a duplicate. To record a different worker, use Add a worker.',
    // Shown once a gate-recorded name has been edited: the row has stopped
    // claiming to know who this is, which is the honest state.
    unlinkedNote: 'Not linked to a gate check-in. This row records the name as typed.',
    // The register cannot be filed with nothing in it.
    nothingToFileTitle: 'Nothing to file',
    nothingToFileBody: 'Every row is empty. Add a worker and a certification before signing.',

    // A row with a card number and no name asserts something about a man the
    // document does not identify. It is dropped at filing either way — this is
    // the sentence that stops it happening behind his back. Shown at SIGN, not
    // on Next: a half-typed row is ordinary work mid-shift.
    // Appended when dropping the rows above leaves the register with nothing.
    // The reason comes first and this second — a CP told only "nothing to
    // file" has been given the consequence and not the cause.
    nothingLeftBody: 'That leaves nothing to file, so the register cannot be signed yet.',
    unnamedRowsTitle: 'Some rows name no worker',
    unnamedRowsBody: 'A certification row has to say whose card it is, so these rows will not be filed: {rows}. Add the worker’s name, or delete the row.',

    // A worker the gate turned away for missing OSHA. He is on the register as
    // DENIED — never as a certification — because the one fact the gate
    // established is that he had none.
    deniedBadge: 'DENIED — MISSING OSHA (turned away at gate, not admitted)',
    // NOT a refusal. He was admitted. This says the SYSTEM could not read
    // his card, which the register was previously silent about -- the row
    // showed a class it had not verified and read as a credential on file.
    unverifiedBadge: 'UNVERIFIED — card could not be read (admitted; not a verified credential)',

    // Step 2 — review and sign.
    reviewHeading: 'Check this before you sign',
    reviewEntries: 'Certifications recorded',
    reviewNothingYet: 'Nothing recorded yet',
    entriesCount_one: '{n} row',
    entriesCount_other: '{n} rows',

    next: 'Next',
    submitAndSign: 'Sign and file',
    savedAutomatically: 'Saved automatically as you go.',
    stepsIncomplete: 'Some steps are still incomplete — you can still sign.',
    stepsAllComplete: 'Every step is filled in.',

    signatureRequiredTitle: 'Signature required',
    signatureRequiredBody: 'Sign the register before filing it.',
    submittedTitle: 'Signed and locked',
    submittedBody: 'This register is now locked. Corrections require an amendment.',
    submittedOfflineBody: 'Signed and locked on this device. It will sync when you are back online.',
    saveFailedTitle: 'Could not save',

    dateClear: 'Clear',
    dateDone: 'Done',
    notRecorded: 'Not recorded',
  },

  // ── app/logbooks/toolbox_talk.jsx — the safety talk, 4 steps ──────────────
  //
  // EN-ONLY, like every other logbook namespace: NYC DOB §3301.12.3 and OSHA
  // 29 CFR 1926.21 records are filed in English. See EN_ONLY_NAMESPACES.
  //
  // DELIBERATELY ABSENT: the 24 topic labels and the 5 group names. They are
  // printed verbatim on the filed PDF by the backend renderer, so the label
  // must be the SAME string on the device and on the document. They live in
  // toolboxTalkModel.TOPICS.
  toolboxTalk: {

    // Both renderers already refuse to print a nameless attendee, so the row
    // could only ever reach the STORED record — and it carried two ticks
    // against a man nobody can identify.
    // A talk has to touch all five subjects. The gate asked for a TOTAL, so
    // five PPE ticks filed as a complete talk with nothing said about height,
    // hazards, equipment or the public.
    topicGroupMissingTitle: 'Some topics were not covered',
    topicGroupMissingBody: 'A talk has to cover every topic tab. Nothing is ticked under: {groups}. Open each tab and tick what you discussed.',
    unnamedAttendeeTitle: 'Some rows name no worker',
    unnamedAttendeeBody: 'An attendance record has to say who was there, so these rows will not be filed: {rows}. Add the name, or delete the row.',
    unnamedAttendeeMarked: 'marked present',
    // Device round 4. Step 1 is the one gated step (finding 8) and the weekly
    // gap is ruling C — the men who worked this week without a talk, whom the
    // daily roster never offered.
    requiredField: 'Required field',
    step1Required: '{n} still to fill in before you can continue.',
    weeklyGapCount_one: '1 other worked this week without a talk',
    weeklyGapCount_other: '{n} others worked this week without a talk',
    weeklyGapHint: 'A toolbox talk covers the week. These men were on site this week but are not on today’s check-in list. Add anyone who attended this talk.',
    weeklyGapAdd: 'Add {name} to the roster',
    weeklyGapAddAll: 'Add all {n}',
    addedFromWeek: 'Added from this week — your assertion, not a gate check-in',
    screenTitle: 'Tool Box Talk',
    screenSub: 'NYC DOB §3301.12.3 — Safety Meeting',

    stepOf: 'Step {n} of {m}',
    step1Title: 'The talk',
    step2Title: 'Topics covered',
    step3Title: 'Who attended',
    step4Title: 'Review and sign',

    // Step 1.
    fLocation: 'Location',
    fCompany: 'Company',
    fTypeOfWork: 'Type of work',
    fMeetingTime: 'Time of the talk',
    fPerformedBy: 'Performed by',
    phField: 'Not recorded',
    phTime: 'Tap to choose a time',

    // Step 2.
    topicsHint: 'Tick what you covered. Anything not ticked is not on the record.',
    topicsCount: '{n} covered',

    // Step 3.
    rosterHint: 'Built from the workers who checked in today. Add anyone the gate missed.',
    noAttendees: 'Nobody has checked in yet. Add anyone who attended.',
    addAttendee: 'Add someone',
    removeAttendee: 'Remove this row',
    attendeeOf: 'Attendee {n} of {m}',
    colName: 'Name',
    colTitle: 'Title',
    colCompany: 'Company',
    colTime: 'Checked in',
    phName: 'Name',
    phTitle: 'Trade or title',
    phCompany: 'Company',
    // A worker is NOT required to sign a toolbox talk — the CP's signature over
    // the roster is the legal attestation. These two are markers, not
    // signatures, and the copy must not imply otherwise.
    presentMark: 'Mark present',
    presentOn: 'Marked present',
    gateConfirmed: 'Confirmed at the gate',
    gateNote: 'A worker who did not tap at the gate is still on the roster.',

    // Step 4.
    reviewHeading: 'Check this before you sign',
    reviewTopics: 'Topics covered',
    reviewAttendees: 'On the roster',
    reviewNothingYet: 'Nothing recorded yet',
    attendeesCount_one: '{n} worker',
    attendeesCount_other: '{n} workers',
    signAttests: 'Your signature attests that this talk was delivered to the workers listed.',

    next: 'Next',
    submitAndSign: 'Sign and file',
    savedAutomatically: 'Saved automatically as you go.',
    stepsIncomplete: 'Some steps are still incomplete — you can still sign.',
    stepsAllComplete: 'Every step is filled in.',

    signatureRequiredTitle: 'Signature required',
    signatureRequiredBody: 'Sign the talk before filing it.',
    submittedTitle: 'Signed and locked',
    submittedBody: 'This talk is now locked. Corrections require an amendment.',
    submittedOfflineBody: 'Signed and locked on this device. It will sync when you are back online.',
    saveFailedTitle: 'Could not save',

    dateClear: 'Clear',
    dateDone: 'Done',
    notRecorded: 'Not recorded',
  },

  // ── app/logbooks/scaffold_maintenance.jsx — the shed inspection, 3 steps ───
  //
  // EN-ONLY for the same reason as oshaLog above.
  //
  // DELIBERATELY ABSENT: the 19 inspection questions and the four shed types.
  // They are the DOB form's own wording, printed verbatim on the filed PDF by
  // backend/server.py:13329-13349, and the label must be the SAME string on
  // the device and on the document. They live in scaffoldMaintenanceModel and
  // are asserted against the renderer's copy.
  scaffoldMaintenance: {
    screenTitle: 'Scaffold Maintenance Log',
    screenSub: 'NYC DOB — Daily Inspection',

    stepOf: 'Step {n} of {m}',
    step1Title: 'The scaffold',
    step2Title: 'The checks',
    step3Title: 'Review and sign',

    // Step 1 — the shed.
    shedHint: 'Carried over from the last inspection on this project. Change anything that is no longer true.',
    fErector: 'Name of scaffold erector',
    fRenter: 'Renters name',
    fPermit: 'Permit #',
    fInstalled: 'Installation date',
    fExpires: 'Expiration',
    fPhone: 'Phone #',
    fHeight: 'Scaffold height',
    fPlatforms: 'Number of platforms decked',
    fShedType: 'Shed type',
    phField: 'Not recorded',
    phDate: 'MM/DD/YYYY',

    // Step 2 — the 19 checks.
    checksHint: 'Answer every item. N/A is a real answer — an item left blank is not.',
    answeredOf: '{n} of {m} answered',
    questionOf: 'Item {n} of {m}',

    // Step 3 — review and sign.
    reviewHeading: 'Check this before you sign',
    reviewShed: 'The scaffold',
    reviewChecks: 'The checks',
    reviewUnanswered: '{n} still unanswered',
    reviewAllAnswered: 'All {m} answered',
    reviewNothingYet: 'Nothing recorded yet',

    next: 'Next',
    submitAndSign: 'Sign and file',
    savedAutomatically: 'Saved automatically as you go.',
    stepsIncomplete: 'Some steps are still incomplete — you can still sign.',
    stepsAllComplete: 'Every step is filled in.',

    signatureRequiredTitle: 'Signature required',
    signatureRequiredBody: 'Sign the inspection before filing it.',
    submittedTitle: 'Signed and locked',
    submittedBody: 'This inspection is now locked. Corrections require an amendment.',
    submittedOfflineBody: 'Signed and locked on this device. It will sync when you are back online.',
    saveFailedTitle: 'Could not save',

    dateClear: 'Clear',
    dateDone: 'Done',
    notRecorded: 'Not recorded',
  },

  // ── app/logbooks/concrete_operations.jsx — the pour, 4 steps ──────────────
  //
  // EN-ONLY for the same reason as oshaLog above.
  //
  // DELIBERATELY ABSENT: the four formwork item labels. They are printed
  // verbatim on the filed PDF by backend/server.py:13415-13420 and again on the
  // combined report at :19932-19937, so the label must be the SAME string on
  // the device and on the document. They live in concreteOperationsModel and
  // are asserted against the renderers' copies.
  concreteOperations: {
    screenTitle: 'Concrete Operations Log',
    screenSub: 'Pour Record and Formwork Inspection',

    stepOf: 'Step {n} of {m}',
    step1Title: 'The pour',
    step2Title: 'Slump tests',
    step3Title: 'Formwork inspection',
    step4Title: 'Review and sign',

    // Step 1 — the pour.
    pourHint: 'What was poured, where it came from, and the conditions it went in under.',
    fPourLocation: 'Pour location',
    fSupplier: 'Concrete supplier',
    fMixDesign: 'Mix design',
    // No unit is offered because the form captures none — the renderers print
    // volume and temperature exactly as typed.
    fVolumeOrdered: 'Volume ordered',
    fTemperature: 'Temperature',
    fWeather: 'Weather',
    phField: 'Not recorded',

    // Step 2 — the slump tests.
    slumpHint: 'One row per test. A result you did not take stays blank — a blank prints as nothing, never as a fail.',
    slumpOf: 'Test {n} of {m}',
    addSlump: 'Add a slump test',
    removeSlump: 'Remove this test',
    fTime: 'Time',
    phTime: 'Tap to choose a time',
    fSlumpValue: 'Slump (in)',
    phSlumpValue: 'Not recorded',
    fResult: 'Result',
    resultPass: 'PASS',
    resultFail: 'FAIL',

    // Step 3 — the formwork.
    formworkHint: 'Answer every item. A NO is a real answer — an item left blank prints as not recorded.',
    answeredOf: '{n} of {m} answered',

    // Step 4 — review and sign.
    reviewHeading: 'Check this before you sign',
    reviewPour: 'The pour',
    reviewSlumps: 'Slump tests recorded',
    reviewFormwork: 'Formwork inspection',
    reviewUnanswered: '{n} still unanswered',
    reviewAllAnswered: 'All {m} answered',
    reviewNothingYet: 'Nothing recorded yet',
    slumpCount_one: '{n} test',
    slumpCount_other: '{n} tests',

    next: 'Next',
    submitAndSign: 'Sign and file',
    savedAutomatically: 'Saved automatically as you go.',
    stepsIncomplete: 'Some steps are still incomplete — you can still sign.',
    stepsAllComplete: 'Every step is filled in.',

    signatureRequiredTitle: 'Signature required',
    signatureRequiredBody: 'Sign the pour record before filing it.',
    submittedTitle: 'Signed and locked',
    submittedBody: 'This pour record is now locked. Corrections require an amendment.',
    submittedOfflineBody: 'Signed and locked on this device. It will sync when you are back online.',
    saveFailedTitle: 'Could not save',

    dateClear: 'Clear',
    dateDone: 'Done',
    notRecorded: 'Not recorded',
  },

  // ── app/logbooks/crane_operations.jsx — the crane, 4 steps ────────────────
  //
  // EN-ONLY for the same reason as oshaLog above.
  //
  // DELIBERATELY ABSENT: the fifteen pre-operation check labels. They are
  // printed verbatim on the filed PDF by backend/server.py:13299-13315 and
  // again on the combined report at :19556-19574, so the label must be the SAME
  // string on the device and on the document. They live in craneOperationsModel
  // and are asserted against the renderers' copies.
  craneOperations: {
    screenTitle: 'Crane Operations Log',
    screenSub: 'Pre-Lift Checks and Lift Log',

    stepOf: 'Step {n} of {m}',
    step1Title: 'The crane',
    step2Title: 'Pre-operation checks',
    step3Title: 'Lift log',
    step4Title: 'Review and sign',

    // Step 1 — the crane and its operator.
    craneHint: 'The machine and the man on the sticks. The licence number is what an inspector checks first.',
    fCraneType: 'Crane type',
    fCraneId: 'Crane ID / serial number',
    fOperatorName: 'Operator name',
    fOperatorLicense: 'Operator licence number',
    phField: 'Not recorded',

    // Step 2 — the fifteen checks.
    preOpHint: 'Answer every item before the first pick. A NO is a real answer — an item left blank prints as not recorded.',
    answeredOf: '{n} of {m} answered',
    itemOf: 'Item {n} of {m}',

    // Step 3 — the lift log.
    liftHint: 'One row per pick. Weight and radius are recorded exactly as you enter them.',
    liftOf: 'Lift {n} of {m}',
    addLift: 'Add a lift',
    removeLift: 'Remove this lift',
    fTime: 'Time',
    phTime: 'Tap to choose a time',
    fDescription: 'Description',
    phDescription: 'What was picked',
    fLoadWeight: 'Load weight',
    fRadius: 'Radius',
    phNumber: 'Not recorded',

    // Step 4 — review and sign.
    reviewHeading: 'Check this before you sign',
    reviewCrane: 'The crane',
    reviewPreOp: 'Pre-operation checks',
    reviewLifts: 'Lifts recorded',
    reviewUnanswered: '{n} still unanswered',
    reviewAllAnswered: 'All {m} answered',
    reviewNothingYet: 'Nothing recorded yet',
    liftCount_one: '{n} lift',
    liftCount_other: '{n} lifts',

    next: 'Next',
    submitAndSign: 'Sign and file',
    savedAutomatically: 'Saved automatically as you go.',
    stepsIncomplete: 'Some steps are still incomplete — you can still sign.',
    stepsAllComplete: 'Every step is filled in.',

    signatureRequiredTitle: 'Signature required',
    signatureRequiredBody: 'Sign the crane log before filing it.',
    submittedTitle: 'Signed and locked',
    submittedBody: 'This crane log is now locked. Corrections require an amendment.',
    submittedOfflineBody: 'Signed and locked on this device. It will sync when you are back online.',
    saveFailedTitle: 'Could not save',

    dateClear: 'Clear',
    dateDone: 'Done',
    notRecorded: 'Not recorded',
  },

  // ── app/logbooks/excavation_monitoring.jsx — the cut, 4 steps ─────────────
  //
  // EN-ONLY for the same reason as oshaLog above.
  //
  // DELIBERATELY ABSENT: the soil types and protection systems. They are enum
  // VALUES stored in the payload and printed verbatim by both renderers, so the
  // string on the device has to be the string on the document. They live in
  // excavationMonitoringModel.
  excavationMonitoring: {

    // A reading with no address names no building. Dropped at filing either
    // way; this is the sentence that stops it happening behind him.
    unnamedPointTitle: 'A monitoring point needs an address',
    unnamedPointBody: 'These rows record readings but name no building, so they will not be filed: {rows}. Add the address, or delete the row.',
    screenTitle: 'Excavation Monitoring Log',
    screenSub: 'Adjacent-Structure and Vibration Readings',

    stepOf: 'Step {n} of {m}',
    step1Title: 'The excavation',
    step2Title: 'Adjacent structures',
    step3Title: 'Vibration and conditions',
    step4Title: 'Review and sign',

    // Step 1 — the cut.
    cutHint: 'How deep, what you are digging in, and what is holding the sides up.',
    // No unit is offered because the form captures none — both renderers print
    // the depth exactly as typed.
    fDepth: 'Excavation depth',
    fSoilType: 'Soil type',
    fProtection: 'Protection system',
    phField: 'Not recorded',

    // Step 2 — the monitoring points.
    pointsHint: 'One row per building you are watching. Movement is worked out from the two readings.',
    pointOf: 'Point {n} of {m}',
    addPoint: 'Add a building',
    removePoint: 'Remove this building',
    fAddress: 'Address',
    fBaseline: 'Baseline reading',
    fCurrent: 'Current reading',
    fMovement: 'Movement',
    movementDerived: 'Worked out from the two readings above.',
    phAddress: 'Building address',
    phReading: 'Not recorded',

    // Step 3 — vibration and conditions.
    vibrationHint: 'A current reading only means something next to a threshold. Record both or neither.',
    fThreshold: 'Threshold',
    fCurrentReading: 'Current reading',
    overThresholdTitle: 'Over threshold',
    overThresholdBody: 'The current reading is above the threshold. Review and take corrective action.',
    withinThreshold: 'Within threshold',
    conditionsLabel: 'Conditions',
    fGroundwater: 'Groundwater observed',
    fAtmospheric: 'Atmospheric testing performed',
    yes: 'Yes',
    no: 'No',

    // Step 4 — review and sign.
    reviewHeading: 'Check this before you sign',
    reviewCut: 'The excavation',
    reviewPoints: 'Monitoring points recorded',
    reviewVibration: 'Vibration',
    reviewConditions: 'Conditions',
    reviewNothingYet: 'Nothing recorded yet',
    pointCount_one: '{n} building',
    pointCount_other: '{n} buildings',

    next: 'Next',
    submitAndSign: 'Sign and file',
    savedAutomatically: 'Saved automatically as you go.',
    stepsIncomplete: 'Some steps are still incomplete — you can still sign.',
    stepsAllComplete: 'Every step is filled in.',

    signatureRequiredTitle: 'Signature required',
    signatureRequiredBody: 'Sign the readings before filing them.',
    submittedTitle: 'Signed and locked',
    submittedBody: 'These readings are now locked. Corrections require an amendment.',
    submittedOfflineBody: 'Signed and locked on this device. It will sync when you are back online.',
    saveFailedTitle: 'Could not save',

    dateClear: 'Clear',
    dateDone: 'Done',
    notRecorded: 'Not recorded',
  },

  // ── app/logbooks/hot_work.jsx — the burn permit, 4 steps ──────────────────
  //
  // EN-ONLY for the same reason as oshaLog above.
  //
  // DELIBERATELY ABSENT: the seven precaution labels and the five work types.
  // The precautions are printed verbatim on the filed permit by
  // backend/server.py:13260-13268 and again at :19509-19517, and work_type is
  // an enum VALUE stored in the payload — so both must be the SAME string on
  // the device and on the document. They live in hotWorkModel.
  hotWork: {
    screenTitle: 'Hot Work Permit',
    screenSub: 'Burn Permit and Fire Watch',

    stepOf: 'Step {n} of {m}',
    step1Title: 'The work',
    step2Title: 'Timing',
    step3Title: 'Precautions',
    step4Title: 'Review and sign',

    // A failed load with no local draft. Said out loud: a blank permit reads as
    // "none exists for today" and invites a second one for the same burn.
    offlineDetail: 'Could not check for an existing permit. You can still fill this in — it saves on this device and syncs when you reconnect.',

    // Step 1 — the work.
    workHint: 'What is being burned, where, and by whom.',
    fWorkType: 'Type of hot work',
    fLocation: 'Location',
    fWorkerName: 'Worker name',
    fWorkerCert: 'Worker certification number',
    phField: 'Not recorded',

    // Step 2 — the timing.
    timingHint: 'When the work runs, and who watches for fire after it stops.',
    fStartTime: 'Start time',
    fEndTime: 'End time',
    fFireWatchUntil: 'Fire watch until',
    fireWatchDerived: '(default: work end + 30 min)',
    needsEndTime: 'Choose an end time above',
    fFireWatchName: 'Fire watch person',
    phTime: 'Tap to choose a time',

    // Step 3 — the seven precautions.
    precautionsHint: 'Answer every item before the first spark. A NO is a real answer — an item left blank prints as not recorded.',
    answeredOf: '{n} of {m} answered',
    itemOf: 'Item {n} of {m}',

    // Step 4 — review and sign.
    reviewHeading: 'Check this before you sign',
    reviewWork: 'The work',
    reviewTiming: 'Timing',
    reviewPrecautions: 'Precautions',
    reviewUnanswered: '{n} still unanswered',
    reviewAllAnswered: 'All {m} answered',
    reviewNothingYet: 'Nothing recorded yet',

    next: 'Next',
    submitAndSign: 'Sign and file',
    savedAutomatically: 'Saved automatically as you go.',
    stepsIncomplete: 'Some steps are still incomplete — you can still sign.',
    stepsAllComplete: 'Every step is filled in.',

    signatureRequiredTitle: 'Signature required',
    signatureRequiredBody: 'Sign the permit before filing it.',
    submittedTitle: 'Signed and locked',
    submittedBody: 'This permit is now locked. Corrections require an amendment.',
    submittedOfflineBody: 'Signed and locked on this device. It will sync when you are back online.',
    saveFailedTitle: 'Could not save',

    dateClear: 'Clear',
    dateDone: 'Done',
    notRecorded: 'Not recorded',
  },

  // ── app/logbooks/ssc_daily_safety_log.jsx — the daily narrative, 4 steps ──
  //
  // EN-ONLY for the same reason as oshaLog above.
  //
  // DELIBERATELY ABSENT: the five compliance labels and the three narrative
  // prompts. They are printed verbatim on the filed PDF by
  // backend/server.py:13529-13535 and :13585-13589, and again on the combined
  // report, so the label must be the SAME string on the device and on the
  // document. They live in sscDailySafetyLogModel.
  sscDailySafetyLog: {

    // SIGN ONCE, FREEZE AT END OF DAY — the same sentence daily_jobsite
    // shows, for the same reason: an SSC told only "filed" would not add
    // the afternoon's incidents.
    signedStaysOpen: 'Signed. This log stays open for the rest of the day — add incidents or conditions as they happen. It closes overnight.',
    screenTitle: 'SSC/SSM Daily Safety Log',
    screenSub: 'Site Safety Coordinator — Daily Record',

    stepOf: 'Step {n} of {m}',
    step1Title: 'The site',
    step2Title: 'Compliance',
    step3Title: 'The narrative',
    step4Title: 'Review and sign',

    // Step 1 — the site.
    siteHint: 'Where this is, how many men were on it, and what the weather did.',
    fAddress: 'Project address',
    fSsp: 'Site Safety Plan #',
    fWeather: 'Weather',
    fWorkers: 'Workers on site',
    // The two above come off the project record, so correcting them here would
    // correct one day's log and not the job. Said out loud rather than left as
    // a field that mysteriously will not accept a tap.
    fromProjectNote: 'Carried from the project record. Change it on the project, not on one day’s log.',
    notOnFile: 'Not on file',
    phField: 'Not recorded',

    // Step 2 — the five compliance switches.
    complianceHint: 'Mark what you confirmed today.',
    // The same caveat both filed surfaces already print under this table: an
    // unticked item is a default, not a finding.
    complianceDefaultNote: 'An item you do not mark prints as “No”. It reads as an untouched default, not as a finding you made.',

    // Step 3 — the narrative.
    narrativeHint: 'This log IS these sentences. A prompt left blank prints as “Not recorded” on the filed document.',
    fIncidentDetails: 'Incident Details',
    incidentDetailsHint: 'You marked an incident on the previous step, so the document will ask for this.',
    phNarrative: 'Not recorded',

    // Step 4 — review and sign.
    reviewHeading: 'Check this before you sign',
    reviewSite: 'The site',
    reviewCompliance: 'Compliance',
    reviewNarrative: 'The narrative',
    yes: 'Yes',
    no: 'No',

    next: 'Next',
    submitAndSign: 'Sign and close the day',
    signingClosesDay: 'Signing locks this log. Corrections then need an amendment.',
    savedAutomatically: 'Saved automatically as you go.',
    stepsIncomplete: 'Some steps are still incomplete — you can still sign.',
    stepsAllComplete: 'Every step is filled in.',

    signatureRequiredTitle: 'Signature required',
    signatureRequiredBody: 'Sign the log before closing the day.',
    submittedTitle: 'Signed and locked',
    submittedBody: 'This log is now locked. Corrections require an amendment.',
    submittedOfflineBody: 'Signed and locked on this device. It will sync when you are back online.',
    saveFailedTitle: 'Could not save',

    notRecorded: 'Not recorded',
  },

  // ── src/components/SignaturePad.js — 5 keys, was the local SIG_STRINGS ─────
  // Only the affirmation UI is localized. The rest of the pad (title, "SIGNER
  // NAME", "Draw signature here", "Clear", "Confirm Signature", the two hints)
  // is still hardcoded English in the component and is NOT moved here — that
  // would be a copy change, not a wiring change.
  // app/logbooks/site_superintendent_log.jsx — the BC 3301.13.13 construction
  // superintendent log. CP/superintendent-facing and read by a DOB inspector;
  // no worker sees it, so it is EN-only like every other logbook editor.
  // THE AGREEMENT TO SIGN ELECTRONICALLY — BB 2024-007 § V.5.
  //
  // EN-ONLY, AND THAT IS A SCOPE STATEMENT RATHER THAN A DECISION THAT SPANISH
  // DOES NOT MATTER. The wording of the consent ITSELF comes from the server
  // and is English-only there too (lib/esra_consent.py carries one text). A
  // Spanish frame around an English agreement would be worse than an English
  // frame: it would imply the agreement had been translated when it has not,
  // and the thing being agreed to is the part that must be understood. If the
  // consent text is ever translated, this namespace comes off the allowlist
  // WITH it, not before.
  esraConsent: {
    screenTitle: 'Signing electronically',
    back: 'Back',
    agree: 'I agree',
    // A DIFFERENT LABEL AFTER A REFUSAL. "I agree" sitting under a paragraph
    // that says he declined reads as though the app had forgotten.
    agreeAfterAll: 'I agree after all',
    decline: 'I do not agree',
    retry: 'Try again',
    // NOT "Cancel" — the log is not cancelled, it is left unsigned.
    backToLog: 'Back to the log — leave it unsigned',

    // ── THE REFUSAL, STATED ────────────────────────────────────────────────
    // An honest dead end: what he cannot do, and what he can do instead. No
    // persuasion, no re-asking the same question in different words. The
    // agreement stays on the page beneath this so he can change his mind, and
    // the button below it says so.
    consentDeclined: 'You did not agree',
    consentDeclinedBody:
      'You cannot file this log electronically without accepting. Paper '
      + 'remains available, and your entry is kept here unsigned. Your '
      + 'decision has been recorded with the date.',
    declinedOn: 'Recorded {date}.',
    declinedNoDate: 'Your decision has been recorded.',

    // Reached by navigating here directly, having already agreed. Says so
    // rather than presenting a decision that has been taken.
    consentAlready: 'You have already agreed',
    consentAlreadyBody:
      'Your agreement to sign electronically is on file. There is nothing to '
      + 'do here.',

    // WHICH WORDING HE IS READING. The record stores the text verbatim against
    // a dated version; a person is entitled to know which one was put in front
    // of him, because that is the thing being kept as evidence.
    versionNote:
      'This wording is recorded with your decision, word for word and dated, '
      + 'so it can be shown later exactly as you read it today.',

    consentNeeded: 'Before you sign',
    consentNeededBody:
      'New York City requires that anyone signing a record electronically has '
      + 'agreed to do so. You only have to do this once. Read the agreement '
      + 'below, then tap I agree.',

    // A DIFFERENT SENTENCE, NOT A REPHRASING. Telling a man who agreed last
    // year that he has never agreed is false, and he will notice.
    consentChanged: 'The agreement has changed',
    consentChangedBody:
      'You agreed to an earlier version of this. The wording below is what is '
      + 'in force now, so we have to ask once more before you sign.',

    consentUnavailable: 'Cannot check your agreement',
    // NAMES WHAT IS MISSING AND WHAT HAPPENS NEXT. It does not say "try again
    // later" and stop: the log is still there, unsigned, and he needs to know
    // that before he decides whether to wait.
    consentUnavailableBody:
      'We could not reach the server to check whether you have agreed to sign '
      + 'electronically, so this cannot be signed yet. Everything you have '
      + 'entered is kept. Check your signal and try again.',

    // Shown on the sign step itself, not in the modal — so the reason is
    // visible without him having to open anything.
    blockedHint: 'You need to agree to sign electronically before signing.',
    blockedAction: 'Read the agreement',
    agreedToast: 'Agreement recorded',

    // THE SERVER NAMES THE CONDITION, THIS OWNS THE WORDING — the same rule
    // LogbookLockBar's gateCopy follows. POST /api/esra-consent refuses with a
    // machine code and no prose, and the server's English `detail` is never
    // rendered. An unmapped code falls back to `genericError`, which is how a
    // new code is noticed rather than leaked to screen as a raw key.
    genericError:
      'That could not be recorded just now. Your entry is kept — try again.',
    code_ESRA_CONSENT_VERSION_STALE:
      'The wording changed while this was open. Close and tap Sign again to '
      + 'read the current version.',
    code_ESRA_CONSENT_NO_SUBJECT:
      'This account could not be identified. Sign out and back in, then try '
      + 'again.',
  },

  siteSuperintendent: {
    screenTitle: 'Site Superintendent Log',
    screenSub: 'BC 3301.13.13 — complete before leaving the site',
    stepPresence: 'Presence',
    stepWork: 'Work & inspection',
    stepFindings: 'Findings & orders',
    stepSign: 'Scope & sign',

    presenceHeading: 'Your presence on site',
    presenceNote: 'Enter the times you arrived on site and left it. They are YOUR statement, not a measurement the app made.',
    departureBeforeArrival: 'Your departure is earlier than your arrival. Correct the times, or tick the box below if you left after midnight.',
    departureBeforeArrivalHint: 'Go back to step 1: your departure is earlier than your arrival. Correct the times, or tick "I left after midnight" if you did.',
    arrivedAt: 'ARRIVED',
    departedAt: 'DEPARTED',
    printedName: 'PRINTED NAME',
    // The picker's own three strings, worded exactly as the four editors that
    // already render TimeField word them. One control must not read four ways.
    phTime: 'Tap to choose a time',
    dateClear: 'Clear',
    dateDone: 'Done',
    // THE MARK ON THE FIELD ITSELF, same words the other editors use so one
    // app does not mark a missing answer two ways.
    requiredField: 'Required field',
    // WHY THE SUBMIT BUTTON IS DEAD, AND WHICH FIELD TO GO AND FILL.
    // {fields} is the labels printed above the controls — ARRIVED, DEPARTED —
    // not the item name: "presence" is not something he can go and fill in.
    // The step number is in the sentence because the fields are four steps
    // behind the button he just tapped.
    presenceHint: 'Go back to step 1 and choose {fields}. BC 3301.13.13 records when you were on the site, so this log cannot be filed without those times.',
    // HE LEFT AFTER MIDNIGHT. Never derived from the two times — see the note
    // in the screen. The label states the calendar day, not "overnight",
    // because that is the fact a reader of the filed log needs.
    departedNextDay: 'I left after midnight, on the following day',
    departedNextDayNote: 'Tick this only if your departure time falls on the day AFTER this log’s date. Nothing works it out from the two times — a 20:00 arrival and a 20:30 departure the next evening look the same either way.',

    // ITEM 2'S THREE STRINGS ARE GONE WITH ITS FIELD. `progressLabel`,
    // `progressPlaceholder` and `progressAdoptedNote` -- the last of which
    // said whose sentence it was, because the box was autofilled from the CP's
    // daily jobsite log. That autofill was the clearest evidence the question
    // was already answered elsewhere, and the operator removed the question.
    // Copy for a control nobody can reach is a promise the screen no longer
    // keeps; the DECLARATION stays, so filed logs still print item 2.
    activitiesLabel: 'WHAT YOU DID, AND WHERE',
    // ONE BOX NOW. The old placeholder here asked for the SECOND box's subject
    // ("Areas and floors you inspected") while the second box's LABEL asked for
    // it again -- the same question twice, in two controls, for one statutory
    // item. The placeholder now describes the one answer wanted.
    activitiesPlaceholder: 'What you inspected, and the areas and floors — e.g. shored the cellar, walked 2nd floor and the north facade',

    inspectionHeading: 'Daily inspection',
    inspectionNote: '1 RCNY 3301-04(f) needs three things on the record: when, where, and what you found.',
    inspectionLocation: 'LOCATION INSPECTED',
    inspectionResult: 'RESULT',
    inspectionResultPlaceholder: 'What the inspection found',

    findingsHeading: 'Unsafe conditions and the orders you gave',
    findingsAdoptedNote: 'These came from the competent person’s daily log for this date, not from you. His form records only WHAT HE SAW and WHO WAS RESPONSIBLE. Where it was seen, and what you ordered, are yours to add on every row — and so is whether it was corrected, unless he ticked that he fixed it on the spot.',
    findingsNote: 'One entry per thing you saw. Items 4 and 5 of the log are two statutory items but one thing that happens — you saw something and you did something about it.',
    findingAdd: 'Add a finding',
    findingLocation: 'WHERE',
    findingObservedAt: 'WHEN',
    findingCondition: 'WHAT YOU SAW',
    findingOrder: 'WHAT YOU ORDERED',
    findingOrderTo: 'GIVEN TO',
    findingCorrected: 'Was it corrected?',
    // THREE ANSWERS, ALL POSITIVE. "Not yet" is not a softer "no" — it says
    // the work is under way, which is a different statement about the site
    // from one left standing. There is deliberately no fourth option meaning
    // "did not say": the gate refuses the row instead.
    correctedYes: 'Corrected',
    correctedNo: 'Not corrected',
    correctedNotYet: 'Not yet — in progress',
    findingRemove: 'Remove',
    noneBoth: 'No unsafe conditions observed and no orders given',
    noneBothNote: 'This is one statement covering BOTH item 4 and item 5. It is your attestation, not a blank.',

    dobHeading: 'Violations, stop work orders and summonses',
    dobNote: 'Pulled from the DOB records this project already holds. Confirm what belongs on this log, and add anything the system has not seen.',
    dobAddManual: 'Add one the system does not have',
    dobNoneToReport: 'None issued or received today',
    incidentsHeading: 'Incidents or damage',
    incidentsNote: 'Including damage to adjoining property.',
    incidentsNoneToReport: 'No incidents or damage today',
    entryPlaceholder: 'Describe it',
    entryAdd: 'Add',

    competentPersonHeading: 'Competent person',
    competentPersonName: 'NAME OF THE COMPETENT PERSON',
    // ── ITEM 8's PICKER ──────────────────────────────────────────────────
    // "Choose" rather than "Select the competent person": the control is one
    // tap and the heading above it already says which item this is.
    cpChoose: 'Choose the competent person',
    cpChange: 'change',
    // THE SECOND TAP. Named for what it is rather than for what it is not —
    // a subcontractor's competent person with no account here is an ordinary
    // case, not an exception being tolerated.
    cpEnterByHand: 'A competent person from another company, with no account here',
    cpRosterFailed: "Could not load your company's competent persons. Check your signal, or enter the name by hand below.",
    // THE CLAIM IS IN THE LABEL, not only in the note. 3301.13.12 makes the
    // absence of a designation lawful ONLY where the superintendent was on
    // site whenever active work occurred, so a bare "none designated" would
    // be an admission filed on one tap. Wording approved by the operator.
    cpNoneDesignated: 'No competent person designated — I was on site at all times active work occurred',
    cpNoneDesignatedNote: '3301.13.12 requires a competent person whenever active work happens and you are not on site. This is your statement that you were here throughout — not a blank.',
    cpTypedLabel: 'NAME OF THE COMPETENT PERSON',
    cpTypedPlaceholder: 'Their full name',
    competentPersonNote: 'Their name goes on the record. Their signature is not collected in this release — the log states that rather than leaving a blank a reader would take for "nobody was designated".',

    // `scopeHeading` / `scopeNote` ARE GONE WITH THE CARD THEY TITLED. They
    // named the items this log does not collect so a reader would take the gap
    // as scope -- but the reader they addressed is reading the FILED SHEET,
    // and the sheet says it itself: _cs_register_rows prints "This log does
    // not record the weekly meeting. It is kept elsewhere." with no help from
    // this screen. The card was the same statement made to the wrong person.

    signHeading: 'Sign and freeze',
    signNote: 'Signing completes this log and locks it, as 3301.13.13 requires before you leave the site.',
    unansweredHint: 'Answer these before signing: {items}',
    signatureHint: 'Tap your signature to affirm it for this log.',
    savedAutomatically: 'Saved automatically as you go.',
    // THE OFFLINE FILING, AND IT SAYS WHAT ACTUALLY HAPPENED. He signed, the
    // log is frozen on this device as 3301.13.13 requires before he leaves,
    // and it has not reached the server yet. Saying "filed and locked" there
    // would be a claim about a record nobody else can see; the durable ON THIS
    // DEVICE ONLY banner carries the rest.
    savedLocallyTitle: 'Signed and frozen on this device',
    savedLocally: 'Saved on this device — it files when you reconnect',
    filed: 'Log filed and locked',
    couldNotFile: 'Could not file this log',
    // NOT A SERVER REFUSAL — there is nothing on the form for him to correct.
    // It says the app declined to claim a filing it could not prove, because
    // "Log filed and locked" over nothing is how a statutory record was lost.
    noRecordReturned: 'The server did not confirm a saved record, so nothing was filed. Your entry is still here — try again.',
  },

  signature: {
    verified: 'VERIFIED',
    unaffirmed: 'UNAFFIRMED',
    affirm: 'Affirm for this document',
    clearResign: 'Clear & Re-sign',
    unaffirmedHint: 'Inherited signature — tap Affirm to attest for this document.',
  },

  // ── app/site/logbooks.jsx — the eight logbook types the inspector screen ───
  // could not render. Labels are the editors' own wording (each editor's
  // constant list is cited in the renderer that uses these keys), so the
  // record an inspector reads on the device matches the form the CP filled.
  // Booleans are rendered as glyphs, not words, so there is no Yes/No key.
  logbookView: {
    // Tab / document titles. The first three carry the labels the tab strip
    // already shipped, moved here verbatim so the whole list resolves the
    // same way — no rendered character changes in English.
    tabDailyJobsite: 'Daily Jobsite',
    tabToolboxTalk: 'Toolbox Talk',
    tabPreshift: 'Pre-Shift Sign-In',
    tabHotWork: 'Hot Work',
    tabCrane: 'Crane Operations',
    tabExcavation: 'Excavation Monitoring',
    tabConcrete: 'Concrete Operations',
    tabScaffold: 'Scaffold Maintenance',
    tabSuperintendent: 'Superintendent Log',
    fSuperintendent: 'Superintendent',
    fOnSite: 'On site',
    // AN ATTESTATION, and the screen names who made it. An unattributed
    // "none" asserts nothing.
    csNoneToReport: 'None to report — attested by',
    // A SCOPE STATEMENT, not an attestation and not a gap.
    csNotCollected: 'This log does not record this item.',
    tabSsc: 'SSC Daily Safety Log',
    tabOsha: 'OSHA / SST Log',
    tabOrientation: 'Subcontractor Orientation',
    tabFallProtection: 'Fall Protection',

    // Shared field + column labels
    fLocation: 'Location',
    fCompany: 'Company',
    fWorker: 'Worker',
    fWeather: 'Weather',
    fTemperature: 'Temperature',
    fTime: 'Time',
    fDescription: 'Description',
    fItem: 'Item',
    fConfirmed: 'Confirmed',
    fStatus: 'Status',
    // A field on the form that the CP never filled. Stated, not implied: the
    // same words the report/PDF surface prints (server.py
    // generate_combined_report), so one record reads the same on both. A blank
    // would be ambiguous — never asked, or asked and unanswered?
    fNotRecorded: '— Not recorded',

    // A PHOTOGRAPH APPENDED AFTER THE CP SIGNED, on the surface where the
    // distinction matters most: this is the tablet a DOB inspector reads
    // standing on the site. THE SAME WORDS the report and the PDF print
    // (server.py _PHOTO_ADDED_AFTER_FILING_LABEL) and the same words the CP's
    // own editor shows (dailyJobsite.photoAddedAfterFiling) — three surfaces,
    // one record, one sentence. logbookViewRenderers.test.cjs holds all three
    // equal, so a reword here fails there rather than making one record read
    // two ways.
    photoAddedAfterFiling: 'Added after filing',

    // Hot work
    hwWorkType: 'Work Type',
    hwWorkerCert: 'Worker Cert #',
    hwStart: 'Start Time',
    hwEnd: 'End Time',
    hwFireWatch: 'Fire Watch',
    hwFireWatchUntil: 'Fire Watch Until',
    hwFireWatchDefault: '(default: work end + 30 min)',
    hwPrecautions: 'Pre-Work Precautions',
    hwPrecaution: 'Precaution',
    p_area_cleared: 'Area Cleared of Combustibles (35 ft)',
    p_fire_extinguisher_present: 'Fire Extinguisher Present',
    p_sprinklers_operational: 'Sprinklers Operational',
    p_combustibles_covered: 'Combustibles Covered / Protected',
    p_fire_watch_assigned: 'Fire Watch Assigned',
    p_ventilation_adequate: 'Ventilation Adequate',
    p_permit_posted: 'Permit Posted at Location',

    // Crane operations
    crType: 'Crane Type',
    crId: 'Crane ID',
    crOperator: 'Operator',
    crLicense: 'Operator License',
    crPreOp: 'Pre-Operation Checklist',
    crLiftLog: 'Lift Log',
    crLoadWeight: 'Load Weight',
    crRadius: 'Radius',
    c_wire_ropes: 'Wire Ropes Inspected',
    c_hooks_latches: 'Hooks & Latches Secure',
    c_brakes: 'Brakes Functional',
    c_outriggers: 'Outriggers Deployed',
    c_load_chart: 'Load Chart Available',
    c_boom_condition: 'Boom Condition OK',
    c_anti_two_block: 'Anti Two-Block Device',
    c_fire_extinguisher: 'Fire Extinguisher Present',
    c_signals_reviewed: 'Signals Reviewed',
    c_area_barricaded: 'Area Barricaded',
    c_wind_speed_checked: 'Wind Speed Checked',
    c_power_lines_clear: 'Power Lines Clear',
    c_load_weight_known: 'Load Weight Known',
    c_rigging_inspected: 'Rigging Inspected',
    c_swing_radius_clear: 'Swing Radius Clear',

    // Excavation monitoring
    exDepth: 'Excavation Depth',
    exSoil: 'Soil Type',
    exProtection: 'Protection System',
    exGroundwater: 'Groundwater Observed',
    exAtmospheric: 'Atmospheric Testing',
    exVibration: 'Vibration',
    exThreshold: 'Threshold',
    exCurrent: 'Current',
    exOver: 'Over threshold',
    exWithin: 'Within threshold',
    exPoints: 'Adjacent-Structure Monitoring Points',
    exBaseline: 'Baseline',
    exMovement: 'Movement',

    // Concrete operations
    coPour: 'Pour Location',
    coSupplier: 'Supplier',
    coMix: 'Mix Design',
    coVolume: 'Volume Ordered',
    coSlumpTests: 'Slump Tests',
    coSlump: 'Slump',
    coResult: 'Result',
    coPass: 'Pass',
    coFail: 'Fail',
    coFormwork: 'Formwork Inspection',
    fw_shores_plumb: 'Shores Plumb',
    fw_bracing_adequate: 'Bracing Adequate',
    fw_formwork_clean: 'Formwork Clean',
    fw_no_gaps: 'No Gaps',

    // Scaffold maintenance
    scErector: 'Scaffold Erector',
    scRenter: 'Renter',
    scPermit: 'Permit #',
    scPhone: 'Phone #',
    scInstall: 'Installation Date',
    scExpiration: 'Expiration',
    scHeight: 'Scaffold Height',
    scPlatforms: 'Platforms Decked',
    scShedType: 'Shed Type',
    scChecklist: 'Inspection Checklist',
    scQuestion: 'Question',
    scAnswer: 'Answer',
    q_signs_on_parapets: 'Are the signs on the parapets?',
    q_base_plates_mudsills: 'Are the base plates and mudsills secured?',
    q_scaffold_pins_bolts: 'Are the scaffold pins and bolts installed?',
    q_legs_poles_plumb: 'Are the legs and poles plumb, braced and not displaced?',
    q_tie_ins_spaced: 'Are tie-ins correctly spaced, properly secured and the correct amount?',
    q_cross_braces: 'Are cross braces fully attached, not bent, and not missing?',
    q_pipe_clamps_tight: 'Are pipe clamps tight?',
    q_window_jacks_tight: 'Are window jacks tight?',
    q_planks_secured: 'Are all the planks secured?',
    q_decking_planks_condition: 'Are decking and planks in good condition?',
    q_deck_fully_planked: 'Is deck fully planked?',
    q_gaps_open_spaces: 'Are there gaps or open spaces on decking?',
    q_guardrails_toe_boards: 'Are the guardrails and toe boards secured at all places where required?',
    q_netting_extension: 'Is the netting extension of full length and height?',
    q_netting_secured: 'Is the netting secured?',
    q_parapet_height: 'Is the parapet the proper height and secured?',
    q_lights_working: 'Are the lights working?',
    q_deck_clean: 'Is the deck clean and free of debris?',
    q_drawings_on_site: 'Drawings on site for inspection?',

    // SSC daily safety log
    sscAddress: 'Project Address',
    sscSsp: 'Site Safety Plan #',
    sscWorkers: 'Workers on Site',
    sscCompliance: 'Compliance',
    // A rendered "off" here may be an untouched default, not a deliberate
    // negative finding — the same caveat the PDF renderer prints.
    sscDefaultNote: 'Compliance items stay unset unless the reviewer marks them.',
    sscNarrative: 'Narrative',
    sscSiteConditions: 'Site Conditions',
    sscViolations: 'Safety Violations Observed',
    sscCorrective: 'Corrective Actions Taken',
    sscIncidentDetails: 'Incident Details',
    s_incidents_reported: 'Incidents Reported',
    s_safety_meetings_held: 'Safety Meetings Held',
    s_fire_protection_in_place: 'Fire Protection in Place',
    s_housekeeping_satisfactory: 'Housekeeping Satisfactory',
    s_ppe_compliance: 'PPE Compliance',

    // OSHA / SST certification log
    oshaCertType: 'Cert Type',
    oshaCard: 'Card #',
    oshaExpiration: 'Expiration',
    oshaSigned: 'Signed',

    // Subcontractor safety orientation
    orTrade: 'Trade',
    orOsha: 'OSHA / SST #',
    orNumber: 'Orientation #',
    orLanguage: 'Language Provided',
    orCompleted: 'Completed',
    orTopics: 'Safety Topics Reviewed',
    orTopic: 'Topic',
    orReviewed: 'Reviewed',
    orAck: 'Worker Acknowledgment',
    orUnsigned: 'UNSIGNED',
    orConductedBy: 'Conducted By (CP)',
    o_hard_hats: 'Hard hats required at all times on site',
    o_safety_boots: 'Safety boots required (steel toe, ANSI rated)',
    o_safety_glasses: 'Safety glasses / eye protection required',
    o_high_vis: 'High-visibility vest required near traffic',
    o_no_horseplay: 'No horseplay, running, or unsafe behavior',
    o_report_hazards: 'Report all hazards to CP immediately',
    o_fall_protection_required: 'Fall protection required at 6 ft and above',
    o_harness_inspection: 'Inspect harness before each use',
    o_ladder_safety: 'Three-point contact on ladders at all times',
    o_scaffold_rules: 'Only use scaffold as erected — no modifications',
    o_emergency_exits: 'Emergency exit locations reviewed',
    o_first_aid: 'First aid kit location reviewed',
    o_emergency_contact: 'Emergency contact numbers provided',
    o_incident_reporting: 'All incidents must be reported immediately',
    o_no_drugs_alcohol: 'Zero tolerance for drugs and alcohol on site',
    o_sign_in_out: 'Must sign in and out every day',
    o_authorized_areas: 'Only enter authorized work areas',
    o_housekeeping: 'Keep work area clean at all times',

    // ── Fall protection equipment ─────────────────────────────────────────
    // THE PDF'S COLUMN NAMES, not the editor's field labels. The editor asks
    // questions ("Impact loaded since last use?"); the filed document has
    // columns, and this screen shows the filed document. Word for word from
    // server.py generate_single_logbook_html, so an inspector reading the
    // tablet and an inspector reading the PDF read the same headings.
    //
    // The notice itself is NOT here — it is fallProtection.standardNotice,
    // held equal to server.py's FALL_PROTECTION_NOTICE by
    // fallProtectionModel.test.cjs. A copy here would be a fourth wording of
    // a sentence whose whole purpose is that there is only one.
    fpRegister: 'Equipment Inspections',
    fpEquipment: 'Equipment',
    fpEquipmentId: 'ID / Serial',
    fpMfgDate: 'Mfg Date',
    fpResult: 'Result',
    fpImpact: 'Impact Loaded',
    fpAnchor: 'Anchor',
    fpFindings: 'Defects & Corrective Actions',
    fpDefect: 'Defect',
    fpAction: 'Action Taken',
  },

  // ── app/reports.jsx — the admin-only report preview panel ─────────────────
  // ── app/logbooks/photos.jsx — photographs for a log that is already filed ──
  //
  // ENGLISH ONLY, on the same rule as dailyJobsite and logbookView: this is a
  // DOB compliance record and the CP who signs it and the inspector who reads
  // it both read English. Listed in EN_ONLY_NAMESPACES with that reasoning.
  //
  // THE ONE SENTENCE TO READ TWICE is `queuedBody`. It says what is true about
  // the DEVICE — the photograph is held here and will upload — and never that
  // it is on the record, because the server has not been told about it. The
  // screen pairs it with toast.warning for the same reason.
  logbookPhotos: {
    screenTitle: 'Photographs',
    back: 'Back',

    // ── THE FILED VIEW (src/components/logbookStepper/FiledLogView.jsx) ────
    // The same catalogue as the photographs screen on purpose: they are two
    // halves of one affordance, and two catalogues are how they come to say
    // different things about the same record.
    filedTitle: 'Filed record',
    filedIntro:
      'This log has been filed. What follows is the record as it stands on the '
      + 'server.',
    filedReadOnly: 'This log is filed and read-only.',
    filedUnreadable:
      'This log is filed. Its contents could not be read on this device right '
      + 'now — the record itself is unchanged.',
    signedBy: 'Signed by',
    signedNoName: 'Signed',
    // NOT "signed by <name>". cp_name is prefilled from the CP's profile long
    // before anybody signs anything, so reading it as a signature would print
    // a fabricated attestation onto a compliance record.
    filedUnsigned: 'Filed without a recorded signature.',
    amendmentLabel: 'Amendment',
    sectionTitle: 'Photographs',
    noneAttached: 'No photographs are attached to this log.',
    addPhotographs: 'Add photographs',
    intro:
      'Photographs may be added to a filed log. Nothing else about the record '
      + 'changes — what was attested to stays exactly as it was filed.',
    takePhoto: 'Take Photo',
    choosePhoto: 'Gallery',
    dismiss: 'Dismiss',
    retry: 'Try again',
    unnamedRow: 'Unnamed row',
    noRows: 'This log has no rows a photograph can be attached to.',
    addedAfterFiling: 'Added after filing',
    heldBadge: 'Waiting to upload',

    addedTitle: 'Photograph added',
    addedBody: 'It is on the record and visible to anyone who can read this log.',

    // HELD, NOT FILED.
    queuedTitle: 'Saved on this device',
    queuedBody:
      'There is no connection right now. The photograph is saved on this device '
      + 'and will upload by itself when there is a connection. You can leave '
      + 'this screen and close the app.',

    failedTitle: 'Photograph not added',
    failedBody: 'The server refused this photograph. Nothing was changed on the record.',
    legacyRow:
      'This log\'s rows were saved before rows carried an identity, so a '
      + 'photograph cannot be attached to one until an administrator runs the '
      + 'activity-identity backfill. An amendment is the alternative.',
    refusedTitle: 'A photograph was refused',
    refusedBody:
      'This photograph was refused by the server and is no longer waiting to '
      + 'upload. It is still in your camera roll.',

    notSavedTitle: 'Photograph not saved',
    notSavedBody:
      'This device could not store the photograph, so nothing was sent. Try '
      + 'again, and check the device has free space.',
    permissionTitle: 'Permission needed',
    permissionBody: 'Allow camera and photo access to add a photograph.',

    unavailableTitle: 'Log unavailable',
    unavailableBody:
      'This log could not be read on this device right now. The record itself '
      + 'is unchanged.',
    noLogBody: 'No log was named.',
    // A DRAFT REACHED BY URL. It is not refused because anything is wrong —
    // it is refused because the ordinary camera is the right way in, and a
    // photograph appended to a draft through the filed-log route is
    // overwritten by that editor's own next save.
    notFiledTitle: 'This log is still open',
    notFiledBody:
      'Photographs are added here only once a log has been filed. While it is '
      + 'still open, use the camera in the log itself.',
    noPhotosTypeTitle: 'No photographs on this log type',
    noPhotosTypeBody:
      'This kind of log does not carry photographs. Its record is complete '
      + 'without them.',
  },

  // {n} is substituted by the caller (this layer has no interpolation).
  reportPreview: {
    failedPhotos: '{n} photo(s) failed processing — they may be missing from this report.',
  },
  // ── app/admin/whatsapp-groups.jsx — connecting a group to a job ───────────
  //
  // Read by an owner, admin or CP. The bot's own messages to the crew are
  // bilingual in one string (see PENDING_GREETING in backend/server.py); this
  // namespace is the app side, where the locale picks one.
  waGroups: {
    title: 'Groups waiting',
    subtitle: 'Groups the assistant is in but not connected to a job yet. Pick the project and confirm — nothing connects on its own.',
    // OFFLINE vs EMPTY. "Nothing waiting" must only appear when the SERVER
    // said the list is empty — a group the bot is sitting silently in is
    // exactly what this screen exists to surface.
    unavailableTitle: 'Groups unavailable',
    unavailableOffline: 'The waiting list could not be fetched offline.',
    unavailableError: 'The waiting list could not be read from the server.',
    emptyTitle: 'Nothing waiting',
    emptyDesc: 'Add the Levelog number to a WhatsApp group and it will appear here.',
    unnamed: 'Unnamed group',
    choose: 'Choose a project',
    matched: 'Matched from the group name — change it if this is wrong',
    confirm: 'Confirm',
    confirmAll: 'Confirm matched',
    hide: 'Hide',
    connectedTitle: 'Connected',
    connectFailTitle: 'Could not connect',
    connectFailBody: 'Please try again',
    offlineTitle: 'Offline',
    offlineConnect: 'Connecting a group needs a connection. Nothing changed.',
    partialTitle: 'Some did not connect',
    hideFailTitle: 'Could not hide',
    deniedTitle: 'Access denied',
    deniedBody: 'Owner, admin or CP access required',
  },

  // ── Download button (Plans & Files) and the web viewer's open-in-browser ──
  // Keys named by fileDownloadPlan.signedUrlErrorKey and fileDownload.js's
  // error codes are looked up by those names; keep them in step.
  multiUpload: {
    uploadingTitle: 'Uploading',
    uploadingMany: 'Uploading {n} files...',
    uploadedTitle: 'Uploaded',
    uploadedAll: '{n} files uploaded',
    someFailedTitle: 'Some files did not upload',
    someFailedBody: '{ok} of {n} uploaded. Not uploaded: {names}',
    photosAddedTitle: 'Photos added',
    photosAddedBody: '{n} photos added',
  },
  fileDownload: {
    downloading: 'Downloading',
    progress: '{pct}% of {total} MB',
    progressUnknown: '{done} MB so far',
    cancel: 'Cancel',
    failTitle: 'Download failed',
    failBody: 'The file could not be downloaded. Try again.',
    network: 'The connection dropped before the file finished. Try again with a better signal.',
    noAccess: 'You do not have access to this file.',
    notStored: 'This file is not available for download yet. It may still be syncing.',
    cancelled: 'Download cancelled.',
    popupBlocked: 'Your browser blocked the download tab. Allow pop-ups for Levelog and try again.',
    shareUnavailable: 'This device has no share option for files.',
    offlineTitle: 'Not available offline',
    offlineBody: 'This file is not saved on this device. Reconnect and try again.',
    // Android saves into Downloads; iPhone's button says Save (share sheet).
    savedTitle: 'Saved to Downloads',
    savedBody: '{name} is in {folder}.',
    notSavedTitle: 'Not saved',
    noFolder: 'Choose a folder in Downloads to save files there.',
    saveFailed: 'Could not save to Downloads. Use the share options instead.',
    pickTitle: 'Choose where to save',
    pickBody: 'Android asks once. Downloads opens next: create or pick a folder (for example "LeveLog") and tap "Use this folder". Files are saved there from now on.',
    pickGo: 'Continue',
    saveLabel: 'Save',
    downloadLabel: 'Download',
  },

  // ── app/projects/[id]/schedule.jsx — import and confirm the project schedule ─
  //
  // ENGLISH ONLY, like the rest of the project reports screens (they carry no
  // translations). The wording is deliberate: the schedule file's own numbers
  // are reported as the file states them; Levelog never estimates or verifies.
  projectSchedule: {
    title: 'Project schedule',
    back: 'Back',
    intro: 'Import the schedule you already have, review what was read, and confirm it. The progress report shows schedule information only from a schedule an admin has confirmed.',
    honesty: 'Completion shown here is as reported in the schedule file. Levelog does not independently verify physical progress, and a percent is shown only if the file itself contains one. Levelog never estimates completion.',
    loadError: 'Could not load the schedule. Check your connection and try again.',
    retry: 'Try again',
    linkTitle: 'Project schedule',
    linkBody: 'Import and confirm the schedule used in the progress report.',
    noneTitle: 'No schedule on file',
    noneBody: 'Once an admin imports and confirms a schedule, the progress report shows its dates and milestones as the file states them. Levelog will not estimate completion.',
    noneReadOnly: 'No schedule is on file for this job. An admin can import one.',
    readOnlyNote: 'Only an admin can import, confirm or remove the schedule.',
    importTitle: 'Import a schedule file',
    importFormats: 'Accepted: Primavera P6 (.xer), MS Project XML (.xml), Excel (.xlsx), CSV, or a text-based PDF.',
    chooseFile: 'Choose a file',
    uploading: 'Reading the file...',
    syncedTitle: 'Found in this job\'s synced files',
    syncedImport: 'Import',
    syncedImportLabel: 'Import this synced file',
    pickError: 'No file was selected.',
    uploadFailed: 'That file could not be read.',
    rateLimited: 'Too many imports just now. Wait a minute and try again.',
    draftTitle: 'Review what was read',
    draftNotConfirmed: 'Not used in reports yet. Check what was read below, then confirm.',
    confirmedTitle: 'Confirmed schedule',
    confirmedNote: 'The progress report uses this schedule.',
    source: 'File',
    format: 'Format',
    dataDate: 'Data date',
    activities: 'Activities',
    milestones: 'Milestones',
    confirmedBy: 'Confirmed by',
    importedAt: 'Imported',
    previewTitle: 'Completion as reported in the schedule file',
    previewNote: 'These are the file\'s own figures. Levelog has not checked them against the work on site.',
    complete: 'Complete',
    inProgress: 'In progress',
    notStarted: 'Not started',
    originalFinish: 'Original finish',
    forecastFinish: 'Finish forecast in the file',
    varianceLate: 'days later than the original finish',
    varianceEarly: 'days earlier than the original finish',
    varianceNone: 'on the original finish date',
    reportedPercent: 'Percent complete stated in the file',
    limitations: 'Limits of this file',
    warnings: 'Could not be read cleanly',
    notUsable: 'No dated activities could be read from this file, so it cannot be confirmed.',
    reviewedLabel: 'I reviewed what was read from this file',
    confirm: 'Confirm schedule',
    confirmReplace: 'Replace confirmed schedule',
    confirming: 'Confirming...',
    confirmedToast: 'Schedule confirmed',
    confirmedToastBody: 'The progress report now uses it.',
    confirmFailed: 'Could not confirm the schedule. Try again.',
    replaceTitle: 'Replace the confirmed schedule?',
    replaceBody: 'The progress report will use the new schedule instead. The current one is kept as superseded and no longer used.',
    replaceCurrent: 'Currently confirmed',
    replaceAction: 'Replace the confirmed schedule',
    cancel: 'Cancel',
    discard: 'Discard draft',
    discardTitle: 'Discard this draft?',
    discardBody: 'Nothing is lost from the confirmed schedule, if there is one.',
    discarded: 'Draft discarded',
    replace: 'Replace',
    stopUsing: 'Stop using',
    stopTitle: 'Stop using this schedule?',
    stopBody: 'The progress report will say no schedule is on file until another is confirmed.',
    stopAction: 'Stop using schedule',
    stopped: 'Schedule no longer used',
    actionFailed: 'That did not work. Try again.',
  },

  // ── The Compliance feature label, everywhere a user sees it ───────────────
  //
  // ONE NAMESPACE FOR ONE LABEL, not one per screen: the project tile
  // (app/project/[id].jsx), the screen title (app/project/[id]/dob-logs.jsx),
  // the delete confirmations (app/projects/index.jsx), the notification
  // settings subtitle (app/settings.jsx) and two help sentences
  // (app/help/troubleshooting.jsx) all name the same feature, and renaming it
  // again should be one edit here. Read by owners, admins and CPs — NOT a
  // logbook and not a filed record, so it carries Spanish like waGroups.
  //
  // `title` is rendered by the screen header through typography.label, which
  // uppercases it — one key serves the tile ("Compliance") and the header
  // ("COMPLIANCE"). The route stays /project/:id/dob-logs.
  //
  // {name} is the project name, substituted by the caller.
  compliance: {
    // After a penalty whose hearing has not happened (backend lib/dob_penalty).
    penaltyHearingPending: '(hearing pending)',
    // An ECB summons: the correction and the case are two facts (backend lib/ecb_case).
    hearingDate: 'Hearing',
    balanceDue: 'Still owed',
    stateCorrectionAccepted: 'Correction accepted, case still open',
    stateCorrectionRejected: 'Correction rejected by DOB',
    stateBalanceDue: 'Money still owed',
    permitFinished: 'Closed',
    title: 'Compliance',
    loadError: 'Could not load compliance data',
    deleteConfirmWeb: 'Delete "{name}"?\n\nThis will permanently remove the project and all its compliance data. This cannot be undone.',
    deleteConfirmNative: 'This will permanently remove "{name}" and all its compliance data. This cannot be undone.',
    notificationPrefsSubtitle: 'Tune which compliance signals reach you and how',
    helpCheckTracking: 'Open the project\'s Compliance page (gear icon). Confirm "Enable DOB Tracking" is on. If it\'s off, no DOB data will pull for the project.',
    helpEditBin: 'If the BIN was already auto-resolved to the wrong building, open the Compliance page (gear icon) and edit the BIN field directly.',
  },

  // ── app/project/[id]/dob-logs.jsx — DOT holiday construction embargo ─────
  // Shown Nov 1 – Jan 2 when an active DOT permit whose work dates overlap
  // Nov 15 – Jan 2 has no waiver (stipulation 410). `{n}` and `{list}` are
  // substituted at the call site. Two keys rather than one with "(s)".
  dotEmbargo: {
    banner: 'Holiday embargo Nov 15 – Jan 2: {n} active DOT permits have no waiver.',
    bannerOne: 'Holiday embargo Nov 15 – Jan 2: 1 active DOT permit has no waiver.',
    permits: 'Permits: {list}',
    action: 'Apply for a waiver or stop work Nov 15 – Jan 2.',
    // (The temporary coverage note was removed by DOT Phase 1 B: permits filed
    // by street segment are matched now, by permittee + confirmed frontage.)
    // A permit whose DOT stipulations could not be read: shown, never emailed.
    unverifiedTitle: 'Holiday embargo Nov 15 – Jan 2: check these permits',
    unverified: 'Waiver not verified: {list}',
  },

  // ── app/project/[id]/dob-logs.jsx — how fresh the complaint list is ──────
  // 546 Saratoga, 2026-11-10: two DOB safety complaints were on BIS while this
  // screen's Complaints tab said "No records of this type". NYC Open Data is a
  // daily extract; the line says what was checked and when.
  dobFreshness: {
    live: 'Complaints checked on DOB BIS {ago}.',
    notLive: 'Not checked on DOB BIS recently. NYC Open Data updates once a day, so a complaint filed today may not show here until tomorrow afternoon.',
    failed: 'The last DOB BIS check failed ({error}).',
    // Shadow mode reads BIS but adds nothing to this list yet: never "none".
    shadow: 'DOB BIS is being checked in a trial mode that does not add records here yet. NYC Open Data updates once a day, so a complaint filed today may not show here until tomorrow afternoon.',
    openData: 'NYC Open Data read {ago}.',
    justNow: 'just now',
    minutes: '{n} min ago',
    hours: '{n} h ago',
  },

  // ── app/project/[id]/dob-logs.jsx — the DOT tab (DOT Phase 1 B) ──────────
  // src/components/DotCompliancePanel.jsx. Setup (frontages + permittee
  // names), "needs confirmation" (another permittee on the block), and the
  // project's permits. `{…}` placeholders are substituted at the call site.
  dotCompliance: {
    tabLabel: 'DOT Permits',
    showing: 'Showing: DOT permits',
    setupTitle: 'Set up DOT permit matching',
    setupIntro: 'Most DOT permits are filed by street block, not by address. Confirm the blocks your site fronts and the names your permits are filed under.',
    suggestedNote: 'Suggested from permits already matched to your address.',
    fallbackNote: 'No permits matched yet. These are blocks DOT has listed on {street}.',
    noSuggestions: 'Nothing to suggest yet. Add your frontage by hand.',
    permitteesLabel: 'Permits filed under',
    frontagesLabel: 'Your blocks (frontages)',
    frontageText: '{on} from {from} to {to}',
    frontageOneCross: '{on} at {cross}',
    seenOn: '{n} permits',
    seenOnOne: '1 permit',
    suggestedBy: 'Suggested by {name}',
    suggestedByUnknown: 'Suggested by a superintendent',
    pendingSuggestion: 'Waiting for an admin or Site Manager/PM to confirm.',
    confirm: 'Confirm',
    edit: 'Edit',
    cancel: 'Cancel',
    remove: 'Remove',
    addFrontage: 'Add frontage',
    suggestFrontage: 'Suggest a frontage',
    addPermittee: 'Add name',
    onStreet: 'Street',
    fromStreet: 'From cross street',
    toStreet: 'To cross street',
    permitteeName: 'Permittee name as DOT writes it',
    readOnly: 'A company admin or Site Manager/PM confirms this setup.',
    confirmedTitle: 'DOT setup confirmed',
    confirmedSummary: '{frontages} blocks, {permittees} permittee names',
    nextCheck: 'Permits on these blocks appear after the next DOT check (every 2 hours).',
    suggestionSent: 'Suggestion sent. An admin or Site Manager/PM will confirm it.',
    needsTitle: 'Needs confirmation',
    needsPrompt: 'Permit by {permittee} on your block. Yours?',
    unknownPermittee: 'another company',
    accept: 'Yes, ours',
    reject: 'Not ours',
    needsOlder: '{n} older permits by others on your block are not listed.',
    permitsTitle: 'Permits',
    groupActive: 'Active',
    groupExpiring: 'Expiring within 14 days',
    groupExpired: 'Expired',
    renewedBy: 'Renewed by {permit}',
    waiverMissing: 'No holiday embargo waiver',
    waiverUnverified: 'Waiver not verified',
    workDates: 'Work {start} – {end}',
    daysLeft: '{n} days left',
    dayLeft: '1 day left',
    endsToday: 'Ends today',
    permittee: 'Permittee: {name}',
    noPermits: 'No DOT permits on this project yet.',
    loadFailed: 'DOT permits could not be loaded. This is not a clean record.',
    saveFailed: 'That did not save. Try again.',
    frontageInvalid: 'A frontage needs a street and at least one cross street.',
    // DOT Phase 1 A — summonses (OATH, issued by DOT).
    summonsesTitle: 'Summonses',
    noSummonses: 'No DOT summonses on this project.',
    summonsOpen: 'Open',
    summonsSettled: 'Settled',
    summonsOnYourBlock: 'On your block: {segment}',
    summonsNeedsPrompt: 'A DOT summons on your block. Is it yours?',
    itsOurs: "It's ours",
    notOursSummons: 'Not ours',
    rejectedShow: 'Not ours ({n})',
    rejectedHide: 'Hide not ours',
    hearingIn: 'Hearing in {n} days',
    hearingTomorrow: 'Hearing tomorrow',
    hearingToday: 'Hearing today',
    hearingOn: 'Hearing {date}',
    issuedOn: 'Issued {date}',
    balance: 'Balance {amount}',
    totalAmount: 'Total {amount}',
    paidAmount: 'Paid {amount}',
    hearingStatus: 'Hearing: {status}',
    matchedByBbl: 'Matched by block and lot',
    matchedByAddress: 'Matched by address',
    matchedByPermit: 'Matched by permit {permit}',
    matchedByBlock: 'Matched by your block',
    lag: 'DOT publishes permits within a day, summonses in about 3 days, inspections monthly.',
  },

  // ── app/login.jsx — the company picker ─────────────────────────────────
  //
  // One email may hold one account per company (2026-11-06). When the
  // password opens more than one, the login screen asks which company.
  loginPicker: {
    title: 'Choose a company',
    hint: 'This email has an account in more than one company. Pick the one to sign in to.',
    noCompany: 'No company yet (new signup)',
    back: 'Use a different email',
    failed: 'Sign-in did not finish. Try again.',
    failedTitle: 'Sign-in failed',
    sessionExpired: 'Your session expired. Sign in again: anything you had not sent yet is still on this phone and will send.',
    role_admin: 'Admin',
    role_pm: 'Project manager',
    role_cp: 'Competent person',
    role_superintendent: 'Superintendent',
    role_demo: 'Demo account',
  },

  // ── Log out with writes still on the device (src/hooks/useLogoutConfirm) ──
  //
  // Shown only when a logout's drain could not send everything (offline, or
  // the server refused some). What is left is DELETED at logout, so it never
  // replays under the next account to sign in on this device; the copy says
  // so plainly. {n} is the count of queued writes.
  logout: {
    unsentTitle: 'Unsent changes',
    unsentBody: "{n} changes haven't been sent and will be deleted if you log out.",
    unsentBodyOne: "1 change hasn't been sent and will be deleted if you log out.",
    logOutAnyway: 'Log out anyway',
    cancel: 'Cancel',
  },

  // ── app/admin/users.jsx — Add user found a removed account and restored it ─
  adminUserReadd: {
    title: 'Account restored',
    body: 'This person had a removed account in your company. It is back, with the role and details you entered and its history kept.',
  },

  // ── Workers who check in after the Daily Jobsite Log is signed ────────────
  // (backend/lib/late_arrivals.py, ruling 2026-11-18.) A man whose crew is on
  // the log is RECORDED on it; a crew with no card opens a correction.
  lateArrivals: {
    recordedTitle: '{n} arrived after the log was signed',
    recordedTitleOne: '1 arrived after the log was signed',
    recordedBody: "They work for crews already on today's Daily Jobsite Log, so nothing needs to be signed again. They are listed on the signed log as arrived after signing.",
    correctionTitle: '{n} workers arrived after the Daily Jobsite Log was signed',
    correctionTitleOne: '1 worker arrived after the Daily Jobsite Log was signed',
    correctionBody: "{crews} added to a correction of today's log. Tap to review and sign it.",
    newCrews: 'New crews',
    sectionTitle: 'Arrived after signing',
    sectionNote: 'Checked in at the gate after this log was signed. Not part of what was attested to at signing.',
    checkedIn: 'Checked in',
  },
};
