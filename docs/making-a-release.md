# Making a release

Note that the following docs are accurate as of December 2026 for our EKS-hosted
application.

To make a release, follow these steps:
- [ ] Ensure things for the release are merged to `main` branch.
    - In the background, our github actions will ensure that the integration environment
      (https://www.integration.data.gov.uk/) is fully up to date with the changes to main.
- [ ] Create a new release on github;
    - [ ] https://github.com/alphagov/datagovuk/releases
    - [ ] Click draft a new release
    - [ ] Create a new tag from the tip of main with the next version increment
    - [ ] Hit "Generate release notes"
    - [ ] Check that the release notes contain what you expect
    - [ ] Publish the release
- [ ] Go to github actions; https://github.com/alphagov/datagovuk/actions
    - [ ] An action "Create staging deployment PR on release tag" should have started - wait for it to complete
        - The action runs smoke tests against the integration environment and promotes the release image to the staging environment
    - [ ] Check staging
        - https://www.staging.data.gov.uk/version/ should soon match the git commit sha for the release (argoCD manages this)
        - Once the commit sha matches, check that the staging environment has the expected changes and is working correctly with some simple clicking around
    - [ ] An action "Create production deployment PR" will start next - wait for it to complete
        - The action runs smoke tests against the newly promoted staging environment and prepares a PR for the production release
- [ ] Notify the team that a release is about to happen
    - [ ] Paste the release notes in to a slack message to tell the team what is happening
- [ ] Complete the release!
    - [ ] Go to https://github.com/alphagov/govuk-dgu-charts/pulls and approve/merge the release PR which bumps the tag for datagovuk
        - Production argoCD will pick up the change within ~10mins and deploy the release to production
    - [ ] Wait for https://www.data.gov.uk/version/ to update to the expected sha
    - [ ] Check that production is working as expected with some clicking around (and remember to watch #datagovuk-errors on slack!)
