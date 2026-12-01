const PLATFORMS = ['instagram', 'facebook', 'telegram']

export function deliveryErrors(outcomes, enabled) {
  return outcomes.flatMap((outcome) => PLATFORMS
    .filter((platform) => enabled[platform] && outcome[platform]?.error)
    .map((platform) => ({ slug: outcome.slug, platform, error: outcome[platform].error })))
}

export function undeliveredClaimedPlatforms(claims, receipts) {
  return PLATFORMS.filter((platform) => claims[platform] && !receipts[platform])
}
