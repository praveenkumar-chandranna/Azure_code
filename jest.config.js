const { jestConfig } = require('@salesforce/sfdx-lwc-jest/config');

module.exports = {
    ...jestConfig,
    modulePathIgnorePatterns: ['<rootDir>/.localdevserver'],

    // Coverage is collected from every LWC file a test imports (the sfdx-lwc-jest
    // default). Test files themselves must never count towards coverage.
    coveragePathIgnorePatterns: ['/node_modules/', '/__tests__/', '/__mocks__/'],

    // Enforced by `npm run test:unit:coverage`, which the PR_Validation pipeline runs.
    // This is a floor, not a target: set it just below the measured baseline and
    // raise it as tests are added so coverage can only ratchet upwards.
    // TODO: calibrate against the first CI coverage report (text-summary step output).
    coverageThreshold: {
        global: {
            statements: 40,
            branches: 30,
            functions: 40,
            lines: 40
        }
    }
};
