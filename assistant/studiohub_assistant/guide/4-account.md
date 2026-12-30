# Your account and settings

## notifications | Choose what you are told
also: turn off notifications, bell, get told when my shot is approved, mute, alerts, too many messages
open: /notifications Notifications

The bell at the top shows what is new: work sent back or approved, notes, mentions, tasks given to you and more.

1. Press the bell, then **See all notifications**.
2. Under **What to tell me**, turn off the kinds you don't want.

Mentions and requests for your verdict always arrive. Notifications are kept for 90 days.

## desktop-notices | Get a notice on your desktop
also: popup, browser notification, pop up when work comes back, desktop alert
open: /notifications Notifications

1. Press the bell, then **See all notifications**.
2. Under **On this computer**, tick the box and allow notices when the browser asks.

You are told when your work is sent back or approved, or when work is ready for you to review. StudioHub has to be open in a tab, and each browser is set separately.

## morning-summary | Get a summary by e-mail every morning
also: daily summary, morning email, daily email, digest, turn off the morning mail
open: /notifications Notifications

1. Press the bell, then **See all notifications**.
2. Under **Every morning**, tick **E-mail me a summary on working days**.

It comes from 8 in the morning. It lists what came back, unread notes, tasks due or overdue and versions to review. Nothing is sent on a day with nothing to say. The same summary is on **My Work**, under **Today**.

## password | Change your password
also: new password, forgot my password, reset password, can't sign in
open: /settings/account/security Security

1. Open the menu with your name at the top right and choose **My account**.
2. Go to **Security** and press **Change password**. You are then signed out of every device.

If you sign in with your studio directory (LDAP) account, the password is changed in the directory, not in StudioHub. If you can't sign in, use **Forgot password?** on the sign-in page.

## set-password | Set someone else's password
also: change a user's password, someone forgot their password, locked out, give someone a new password, reset a user's password, change someone's e-mail, change a login's email address, change someone's name, first name, last name
needs: identity.user.reset_password
open: /people People

1. Open **People** under **STUDIO** in the sidebar, open the person and go to their **Account** tab.
2. Press **Set password**, type the new password twice and press **Set password** again.
3. Leave **Ask them to choose their own at next sign-in** ticked unless they should keep it. Give them the password yourself: StudioHub does not send it anywhere.

Every session of theirs ends. A login that signs in with the studio directory (LDAP) has no **Set password**: its password is changed in the directory. Your own password is changed under **My account**, with your current one.

**Change e-mail** beside it changes the address a local login signs in with; their person's e-mail follows it. On their person's **Edit** form, a login has **First name** and **Last name** in place of Name, saved to the login; a local login's **Email** too. A directory login's e-mail comes from the directory, and so does its name until you save one here: from then on the directory no longer replaces it at sign-in, until you tick **Use the studio directory's name again** on the same form.

## restore-login | Bring back a deleted or archived login
also: restore a login, undelete a user, deleted account, archived account, someone cannot sign in after they came back, e-mail already used by a deleted login, reactivate a user
needs: identity.user.restore
open: /people People

1. Open **People** under **STUDIO** in the sidebar, open the person and go to their **Account** tab.
2. A deleted login says **Deleted**. Press **Restore** and confirm.

The login can sign in again with its old password, roles and tokens; a token that was revoked stays revoked. An archived login is restored the same way. If you make a new login with an e-mail a deleted login still has, StudioHub refuses it and offers **Restore that login**, which brings the old one back and links it to this person.

## two-factor | Use two-factor authentication
also: 2fa, mfa, authenticator app, lost my phone, recovery code, security code, trusted device
open: /settings/account/security Security

1. Open the menu with your name at the top right and choose **My account**, then **Security**.
2. Under **Two-factor authentication**, press **Turn on** and scan the code with an authenticator app.
3. Save the recovery codes somewhere safe.

If you lose your phone, choose **Use a recovery code** when you sign in and enter one of them. Each works once. With no codes left, ask an administrator.

## sessions | See where you are signed in
also: sign out everywhere, log out other devices, left myself signed in, end a session
open: /settings/account/sessions Sessions

1. Open the menu with your name at the top right and choose **My account**, then **Sessions**.
2. Press **End session** on a device, or **Sign out everywhere else** for all the others.

## theme | Switch between light and dark
also: theme, dark mode, light mode, colours, appearance, too bright
open: /my-work My Work

Press the sun or moon button at the top of the page. Press it again to switch back.

## dcc-panel | Use StudioHub inside Nuke, Maya or Houdini
also: nuke panel, maya, houdini, plugin, access token, api token, sign in to the panel
open: /settings/account/tokens Access tokens

The StudioHub panel shows your tasks inside the application, opens their folders, starts them and submits renders. Your pipeline team installs it.

1. In StudioHub, open the menu with your name and choose **My account**, then **Access tokens**.
2. Press **New token**, then **Token for the DCC panel**. Create it and copy it: it is shown only once.
3. In Nuke, Maya or Houdini, open the StudioHub menu, then **My Work**.
4. Paste the token and press **Sign in**.

Revoking the token on the same page signs the panel out everywhere.

## give-role | Give someone a role or the assistant
also: permissions, access rights, make someone a lead, remove a role, let somebody use the AI assistant, who can do what
needs: identity.role.update
open: /access/people People

1. Open **Access & RBAC** in the sidebar, then **People**.
2. Tick the people and press **Give role…** or **Remove role…**, then choose the role.
3. To let someone use me, tick the box in their **AI Assistant** column.

You can't change your own roles. The change reaches a person at their next page load.

## assistant | What the assistant can do
also: what can you do, help, who are you, what can I ask, examples, how do you work
open: /my-work My Work

I answer from StudioHub, with what you are allowed to see. You can ask me to:

- find a project, shot, asset, task, version or person: "open SH010";
- list tasks, shots and versions: "my tasks in progress";
- count and add up: "hours logged last week per department";
- change a task's status, priority or due date, assign it, log time or add a note;
- change several at once, up to 50: "set SH010_COMP and SH020_COMP to in progress", "assign all unassigned lighting tasks in SQ010 to Priya";
- make new episodes, sequences, shots, assets and tasks: "create episode E001", "create shots SH010 to SH050 in SQ010, step 10", "create comp and lighting tasks for SH010 and SH020";
- create or update records from a CSV or Excel file, up to 500 rows: attach it with the paper clip and write "create these shots";
- explain how something is done here: "how do I submit an image sequence?"

For every change I show you a card that names each record, and nothing happens until you press Confirm. What StudioHub would refuse is left out of the card, with the reason. If one of the others fails after all, none of them is changed.

From a file it is all or nothing: if any row is wrong, I list what to correct and you upload the file again.

I can't delete or archive anything, approve time, or answer questions that are not about StudioHub. I run inside the studio, and nothing you write leaves it.
