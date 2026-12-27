// SPDX-License-Identifier: MIT
import schema from '../schema/akigf-v1.0.schema.json' with { type: 'json' }
import { createValidator } from './core.js'

export { createValidator, type Problem } from './core.js'

/** Validate the original JSON text against the bundled AKIGF v1 schema. */
export const checkArchive = createValidator(schema)
