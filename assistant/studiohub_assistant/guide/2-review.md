# Submitting and reviewing

## submit | Submit work for review
also: send my comp to the supervisor, upload a quicktime, movie, send a version, ready for review, turn in my work, dailies
needs: version.create, task.update
open: /my-work My Work

1. Press **Submit for review** on your task in **My Work**.
2. On **File**, choose a movie or an image.
3. Write what changed in **Note**. Tick the time box if you want to log your hours too.
4. Press **Submit for review**.

StudioHub makes the next version, moves the task to Pending Review, and tells the reviewer when the movie is ready to watch. Only the person the task is assigned to can submit it.

## submit-sequence | Submit an image sequence
also: exr sequence, dpx, frames, png sequence, tiff
needs: version.create, task.update
open: /my-work My Work

1. Press **Submit for review** on your task in **My Work**.
2. Choose **Image sequence**.
3. Use **Choose a folder** or **Choose frames**. EXR, DPX, TIFF, PNG and JPEG work, named like sh010_comp.1001.exr, with no frame missing.
4. Press **Submit for review** and keep the page open until every frame is sent.

If sending stops half way, submit again: the frames go to the same version. If the render is already on the studio's storage, choose **On studio storage** instead, and nothing is uploaded.

## submit-storage | Submit a render that is already on the server
also: without uploading, studio storage, network drive, newest render, path of the render
needs: version.create, task.update
open: /my-work My Work

1. Press **Submit for review** on your task in **My Work**.
2. Choose **On studio storage**. The newest render found for the task is filled in, and others are listed.
3. Or type its path in the project's review folder. A sequence also needs its first and last frame.
4. Press **Submit for review**.

Nothing is uploaded: the server reads the render where it is.

## statuses | What the statuses mean
also: pending review, retake, on hold, in progress, approved, not started, meaning, why is my task in retake, difference
open: /my-work My Work

- **Not Started**: nobody has begun.
- **In Progress**: being worked on.
- **Pending Review**: submitted, and waiting for the reviewer.
- **Retake**: the reviewer sent it back, with a note saying what to fix.
- **Approved**: done. It can be reopened, with a reason.
- **On Hold**: the work is paused. Only a shot can be on hold, not a task.

Retake asks you to fix something. On Hold asks for nothing until the shot is taken up again.

## my-reviews | Find the work waiting for your review
also: what do I have to review, review queue, passed to me, no reviewer, versions to check
needs: version.view, version.update
open: /my-reviews My Reviews

1. Open **My Reviews** in the sidebar.
2. **Assigned to me** has the work whose reviewer you are. **Passed to me** has what a lead has checked and passed on.
3. **My department** is for leads. **No reviewer** has the versions nobody is asked to review: press **Set reviewer** there.
4. Press **Review** on a version, or **Play in Dailies** to go through the whole queue.

## decide | Review a version
also: approve a version, send back with a note, retake, keep going, give feedback, reject, what is keep going
needs: version.update, task.update
open: /my-reviews My Reviews

1. Open the version from **My Reviews** or **Dailies** and watch it.
2. Write what to fix in **Note**. The note can carry the frame you stopped on.
3. Choose one:

- **Approve**: the version and its task are Approved, and the task's open notes are closed.
- **Retake**: both go back to the artist as Retake. A note is needed.
- **Keep going**: both go back to In Progress. The artist carries on, with nothing to fix.

You can't approve a version you made, and approving needs the right to approve tasks. Leads pass good work on instead.

## pass-on | Pass a version to the supervisor
also: lead check, checked by, hand over to supervisor, pass to supervisor, second approval
needs: version.update
open: /my-reviews My Reviews

When a lead has checked work, it goes to the person who approves it.

1. Open the version from **My Reviews** or **Dailies**.
2. Write a note for the supervisor if it helps.
3. Press the button that starts with **Pass to** and names the supervisor.

An asset's work goes to the CG supervisor when the project has one, everything else to the VFX supervisor. The version then shows who checked it. You can't pass on your own work.

## approve-rules | Why you can't approve something
also: can't approve my own task, approve button missing, not allowed to approve, no approve, my own work
open: /my-reviews My Reviews

- Your own work: nobody approves a task they worked on, or a version they made. Someone else has to.
- Your role: approving tasks is for supervisors and production. Leads send work back or pass it on.
- The status: only work that is Pending Review can be approved. Submit it first.
- A shot: it can be approved once every one of its tasks is Approved.

## dailies | Run dailies
also: review session, play versions, screening, dailies notes, send notes to artists, when are artists told
needs: version.view, version.update
open: /dailies Dailies

1. Open **Dailies** in the sidebar. It plays the versions waiting for you. Choose a playlist to play that instead.
2. Decide on each version with **Approve**, **Retake** or **Keep going**. The keys A, R and K do the same.
3. After a playlist, press **Send notes to artists**.

In a playlist session each artist is told once, about every decision on their work, when you send the notes. If you forget, they are sent an hour after the last decision. Outside a playlist, artists are told at each decision.

## playlist | Make and use a playlist
also: what is a playlist for, set of versions, list for client review, add versions to a playlist, order of dailies
needs: playlist.view
open: /playlists Playlists

A playlist is an ordered set of versions, for dailies or a client review.

1. Open **Playlists** in the sidebar and press **New playlist**.
2. Open it, choose a version under **Add a version** and press **Add version**. Use the arrows to change the order.
3. Press **Play in Dailies** to go through it.

You can also tick versions in **My Reviews** and press **Add to playlist**, or use **Add to playlist** on a version's page. Sharing settings are only recorded: nobody outside the studio can open a playlist yet.

## sign-off | Approve a shot
also: shot sign-off, final a shot, can't approve this shot, finish a shot, tasks still open
needs: shot.approve
open: /sign-off Shot sign-off

A shot can be approved once every one of its tasks is Approved.

1. Open **Shot sign-off** in the sidebar and choose the sequence.
2. Tick **Only ready to approve** to see the shots whose tasks are all done.
3. Press **Approve** on the shot.

If a shot has no **Approve** button, one of its tasks is still open: they are listed on its row.

## reopen | Reopen an approved task or shot
also: undo an approval, send an approved shot back, approved by mistake, unapprove
needs: task.approve
open: /tasks Tasks

1. For a task, open it and press **Reopen**. For a shot, press **Reopen** on its row in **Shots**.
2. Write the reason and confirm.

A task goes back to Retake and its artist is told. Its approved shot or asset is reopened with it. Reopening only the shot leaves its tasks as they are.

## publish | Publish a version or make it the hero
also: hero version, what is a hero, unpublish, published, final version
needs: version.publish
open: /versions Versions

An approved version can be published. The hero is the one version its shot or asset is judged by.

1. Open **Versions** in the sidebar and find the approved version.
2. Press **Publish**. A published version is frozen, except its notes and tags.
3. Press **Make hero** to make it the hero. The current hero is replaced.

**Unpublish** makes it editable again. You can't make your own work the hero.
