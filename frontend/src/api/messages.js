// Maps stable backend error codes to user-facing text.
const MESSAGES = {
  network_error: 'Cannot reach InsureHub right now. Check your connection and try again.',
  upstream_unavailable: 'One of our services is temporarily unavailable. Please retry shortly.',
  rate_limited: 'Too many attempts. Please wait a minute and try again.',
  invalid_credentials: 'Email or password is incorrect.',
  email_already_registered: 'An account with this email already exists. Try logging in.',
  token_expired: 'Your session has expired. Please log in again.',
  not_authenticated: 'Please log in to continue.',
  quote_not_found: 'This quote could not be found. Please get a fresh quote.',
  quote_expired: 'This quote has expired. Please get a fresh quote.',
  offer_not_in_quote: 'That plan is no longer part of this quote.',
  nominee_required_for_life: 'A nominee is required for life insurance.',
  policy_not_payable: 'This policy is not awaiting payment.',
  raw_card_data_not_accepted: 'For your safety we never accept raw card numbers here.',
  invalid_instrument: 'That payment detail does not look right.',
  amount_mismatch: 'The amount changed. Please restart checkout.',
  free_look_period_over: 'The 15-day free-look period has ended; this policy can no longer be cancelled.',
  policy_not_active: 'Claims can only be filed on active policies.',
  claim_type_not_valid_for_policy: 'That claim type does not apply to this policy.',
  exceeds_remaining_cover: 'The amount exceeds the cover remaining on this policy.',
  incident_in_future: 'The incident date cannot be in the future.',
  incident_outside_coverage: 'The incident date is outside the policy coverage period.',
  duplicate_claim: 'A claim is already in progress for this policy.',
  invalid_status_transition: 'That action is not allowed in the current status.',
  approved_amount_required: 'Enter the approved amount.',
  approved_amount_exceeds_claim: 'Approved amount cannot exceed the claimed amount.',
  rejection_reason_required: 'Enter a reason for rejection.',
};

export function describeError(err) {
  if (!err) return '';
  const detail = err.detail ?? err.message;
  if (detail === 'validation_error' && Array.isArray(err.body?.errors)) {
    return err.body.errors
      .map((e) => `${e.loc.filter((l) => l !== 'body' && l !== 'details').join('.')}: ${e.msg}`)
      .join('; ');
  }
  return MESSAGES[detail] ?? 'Something went wrong. Please try again.';
}
