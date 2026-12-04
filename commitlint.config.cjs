// Conventional Commits: https://www.conventionalcommits.org
module.exports = {
  extends: ["@commitlint/config-conventional"],
  rules: {
    "type-enum": [2, "always",
      ["feat", "fix", "docs", "chore", "refactor", "test", "ci", "build", "perf", "security", "revert"]],
    "subject-case": [0],
    "header-max-length": [2, "always", 100],
  },
};
