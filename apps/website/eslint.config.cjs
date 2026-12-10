const base = require('@gilberto/eslint-config')

module.exports = [{ ignores: ['.source/**', '.next/**', 'out/**', 'next-env.d.ts'] }, ...base]
