const esModules = ['d3', 'd3-array', 'internmap', 'delaunator', 'robust-predicates'].join('|');

module.exports = {
  preset: 'jest-preset-angular',
  testEnvironment: 'jsdom',
  // Each worker holds about 1 GB of heap with the Angular 22 stack. Jest
  // starts one worker per core by default, so a host with many cores runs
  // out of memory. Cap the workers and restart a worker that grows too big.
  maxWorkers: 4,
  workerIdleMemoryLimit: '1GB',
  setupFilesAfterEnv: ['<rootDir>/setup-jest.ts'],
  modulePaths: ['<rootDir>/src'],
  transformIgnorePatterns: [`node_modules/(?!${esModules}|ngx-markdown|marked|.*.mjs$)`],
  coverageReporters: ['html', 'text', 'text-summary', 'cobertura'],
  reporters: [
    'default',
    ['jest-junit', {outputDirectory: 'coverage', outputName: 'junit-report.xml'}]
  ]
};
