// Process-local fallback for Neon DNS; never changes macOS resolver settings.
const dns = require('node:dns')
const original = dns.lookup
const resolver = new dns.Resolver({ timeout: 2000, tries: 1 })
resolver.setServers(['8.8.8.8', '1.1.1.1'])
dns.lookup = function(host, options, callback) {
  if (typeof options === 'function') { callback = options; options = {} }
  original.call(dns, host, options, (err, ...result) => {
    if (!err || err.code !== 'ENOTFOUND' || !host.endsWith('.aws.neon.tech')) return callback(err, ...result)
    resolver.resolve4(host, (failure, addresses) => {
      if (failure || !addresses?.length) return callback(failure || err)
      callback(null, options?.all ? addresses.map(address => ({ address, family: 4 })) : addresses[0], ...(options?.all ? [] : [4]))
    })
  })
}
