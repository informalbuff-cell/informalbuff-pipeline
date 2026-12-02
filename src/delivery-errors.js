const PLATFORMS = ['instagram', 'facebook', 'telegram']

export function freshMetaStories(outcomes) {
  return outcomes.filter((outcome) => outcome.slug && ['instagram', 'facebook'].some((platform) => {
    const receipt = outcome[platform]
    return receipt?.ok === true && receipt.fresh === true && !receipt.skipped && Boolean(receipt.id)
  }))
}

export function deliveryErrors(outcomes, enabled) {
  return outcomes.flatMap((outcome) => PLATFORMS
    .filter((platform) => enabled[platform] && outcome[platform]?.error)
    .map((platform) => ({ slug: outcome.slug, platform, error: outcome[platform].error })))
}

export function undeliveredClaimedPlatforms(claims, receipts) {
  return PLATFORMS.filter((platform) => claims[platform] && !receipts[platform])
}
