# Trusted installers for Windows and Mac

Windows and Mac warn people about apps from makers they do not know. The build can sign the app so
that these warnings go away. It needs accounts and certificates that only the owner of the app can
get. Until they are saved in GitHub, the installers are built without a signature, as before.

Nothing here has been tried with a real certificate or a real Store account yet. Expect to fix
small things in the first signed build.

## Which one to do first

1. **Microsoft Store (Windows).** Registration is free, both for
   [a person](https://blogs.windows.com/windowsdeveloper/2025/09/10/free-developer-registration-for-individual-developers-on-microsoft-store/)
   and for [a company](https://blogs.windows.com/windowsdeveloper/2026/05/07/publish-to-microsoft-store-as-a-company-now-with-free-registration-and-faster-onboarding/).
   Microsoft signs the app, so people who install it from the Store see no warning.
2. **Apple Developer Program (Mac).** US$99 a year. It also ends the need to allow screen recording
   again after every update.
3. **A Windows certificate**, only if the download outside the Store should be signed too. See the
   warning below before you buy one.

## Where to save the values

In the GitHub repository, open **Settings**, **Secrets and variables**, **Actions**. Passwords and
certificates go under **Secrets**. The three Store names go under **Variables**. Never put any of
them in a file of the project.

If only a part of a set is saved, the build stops and names what is missing.

## Mac

1. Join the Apple Developer Program at https://developer.apple.com/programs/
2. Make a certificate of the kind **Developer ID Application** and save it from Keychain Access as a
   `.p12` file with a password.
3. In App Store Connect, open **Users and Access**, **Integrations**, and make a team key with the
   **Developer** role. Download the `.p8` file. Apple lets you download it only once.
4. Turn both files into text: `base64 -i certificate.p12 | pbcopy` copies the text for you.

| Secret | Value |
| --- | --- |
| `MAC_CERTIFICATE` | The `.p12` file as base64 text |
| `MAC_CERTIFICATE_PASSWORD` | The password of the `.p12` file |
| `APPLE_API_KEY` | The `.p8` file as base64 text |
| `APPLE_API_KEY_ID` | The Key ID shown beside the key |
| `APPLE_API_ISSUER` | The Issuer ID shown above the list of keys |

With the first two, the app is signed. With all five, Apple also checks it (notarization), and only
then does the warning go away.

## Microsoft Store

1. Register at https://developer.microsoft.com/microsoft-store/register
2. Reserve the name of the app in Partner Center.
3. Open **Product identity** of the app and copy these values.

| Variable | Value in Partner Center |
| --- | --- |
| `STORE_IDENTITY_NAME` | Package/Identity/Name |
| `STORE_PUBLISHER` | Package/Identity/Publisher, starts with `CN=` |
| `STORE_PUBLISHER_NAME` | Package/Properties/PublisherDisplayName |

The Store takes only version 1.0.0 or higher, so set these when the app reaches that version. The
build stops with a clear message before that.

The package is saved as `store-package` on the page of each run under **Actions**. Upload the
`.appx` file in Partner Center. The app asks for full access to the computer (`runFullTrust`),
because it records the screen and runs the notes engine. The Store asks for a reason for this.

The tools that talk to Claude, ChatGPT and Gemini are downloaded after the install. Check the Store
rules on this when you send the app in, because the reviewer may ask about it.

## Windows certificate

| Secret | Value |
| --- | --- |
| `WINDOWS_CERTIFICATE` | A `.pfx` file as base64 text |
| `WINDOWS_CERTIFICATE_PASSWORD` | Its password |

Since June 2023, companies that sell these certificates must keep the key on a USB device or in
their own online service, so a new certificate usually does not come as a file. The build can only
use a file today. Ask the seller before you pay. For an online service, the build needs a small
change. A new certificate may also show the SmartScreen warning until enough people have
installed the app.
