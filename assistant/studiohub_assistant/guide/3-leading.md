# Leading and coordinating

## my-team | See how your team is doing
also: who is free, who has work, workload, late in my department, department overview, unassigned tasks
needs: task.view, task.create
open: /my-team My Team

1. Open **My Team** in the sidebar. Choose your department if you are asked.
2. The figures at the top count the people with work, and the tasks to fix, overdue, waiting for review and not assigned.
3. Each person's open tasks are listed below. **Free** names who has none, and **Not assigned** has the tasks nobody has.

A person is in a department when it is set on the project's **Members** tab.

## attention | Find work that is stuck or late
also: needs attention, overdue, waiting too long, sent back many times, next milestone, problems on the project
needs: project.view, task.view, version.view
open: /attention Needs attention

1. Open **Needs attention** in the sidebar.
2. Choose how many days is too long under **Waiting more than**, and how often is too often under **Sent back at least**.

It lists versions waiting for review, tasks sent back again and again, overdue tasks and the next milestone.

## assign | Assign tasks
also: give a task to someone, assign several tasks at once, reassign, change the artist
needs: task.update, task.create
open: /tasks Tasks

1. Open **Tasks** in the sidebar.
2. For one task, press **Edit** and choose the **Assignee**.
3. For several, tick them and press **Assign**, then choose the person.

The list of people shows how much open work each has. You can also ask me, for example "assign SH010_COMP to Priya", and press Confirm. A task has one assignee: to share the work, split it.

## split-task | Split a task between people
also: two artists on one task, share a task, divide work, parts of a task
needs: task.update, task.create
open: /tasks Tasks

1. Open the task and press **Split task**.
2. Name each part, such as a character or a pass, and choose who does it.
3. Share out the hours and press **Split task**.

The task stays as the main part with its own artist. Each part is a task of its own, with its own status and versions, and is listed on the main task.

## approve-time | Approve logged time
also: approve hours, timesheets, approve everyone's hours in one go, reject hours
needs: timelog.approve
open: /timelogs Time logs

1. Open **Timelogs** in the sidebar and choose Submitted as the status.
2. Press **Approve** or **Reject** on an entry. Rejecting asks for a reason, which the person sees.
3. For many at once, tick them and press **Approve**.

You can't approve your own time: it is skipped.

## default-reviewer | How reviewers are chosen
also: default reviewer, who reviews a task when nobody is set, reviewer rules, set the supervisor, cg supervisor
needs: project.view
open: /projects Projects

A new task without a reviewer gets the first of these that fits:

- the reviewer set for its task type;
- the reviewer set for its department;
- the reviewer set for every other task;
- for an asset's task, the CG supervisor;
- the VFX supervisor.

Nobody reviews a task they are assigned to.

1. To change them, open the project and go to its **Reviewers** tab.
2. Press **Add a rule**, choose what it applies to and the reviewer, then press **Save**.
3. **Fill empty reviewers…** gives a reviewer to the tasks that have none.

Changing them needs the right to edit the project.

## create-task | Create a task
also: add a task, new task, many tasks, make tasks for a shot
needs: task.create
open: /tasks Tasks

1. Choose the project in the toolbar, then open **Tasks** in the sidebar.
2. Press **New task**.
3. Give it a code and a title, choose the shot, asset or sequence it is about, and its task type.
4. Choose the assignee, the due date and the estimated hours, then save.

For many at once, use **Bulk add tasks**. Without a reviewer, the project's default one is set.

## create-shot | Create shots
also: new shot, add a shot
needs: shot.create
open: /shots Shots

1. Choose the project in the toolbar, then open **Shots** in the sidebar.
2. For one, press **New shot**, then give its code, sequence and frame range.
3. For many, press **Bulk add shots** and fill or paste the rows, or upload a CSV or Excel file.

## create-episode | Create an episode or a sequence
also: new episode, add an episode, new sequence, add a sequence, set up a season, episodes of a series
open: /episodes Episodes

Only an episodic project has episodes. There, each sequence belongs to an episode, and each shot to a sequence, so make them in that order.

1. Choose the project in the toolbar, then open **Episodes** in the sidebar, or **Sequences**.
2. Press **New episode** or **New sequence**.
3. Give it a code and a name; a sequence on an episodic project also needs its episode. Then save.

Or write it here in the chat, such as "create episode E001" or "create sequence 001 in episode E001", and press Confirm on the card. You need the right to create them.

## bulk | Create or update many records at once
also: bulk create, bulk add, bulk update, bulk edit, bulk upload, mass create, import shots or tasks, upload an Excel or CSV file, paste from a spreadsheet, many episodes, sequences, shots, assets or tasks in one go
open: /shots Shots

You can do this for episodes, sequences, shots, assets and tasks, on their own pages:

1. Choose the project in the toolbar, then open the page in the sidebar, such as **Shots** or **Tasks**.
2. Press the **Bulk add** button, such as **Bulk add shots**.
3. Fill or paste the rows, or press **Upload file** for a CSV or Excel file. **Download template** gives you the columns.
4. Press **Validate & Resolve**. Rows that can't be used are listed with the reason: correct them in the file, then press **Upload again**.
5. Press **Review Execution Preview**, check the list, then press **Execute Bulk Operation**.

From a file, new codes are created and codes that exist are updated with the cells you filled in. An empty cell changes nothing.

To give many records the same value, tick them in the list and use **Edit fields**.

Or do it here in the chat, and I show you a card to confirm:

- attach a CSV or Excel file with the paper clip and write "create these shots";
- write it: "create shots SH010 to SH050 in SQ010, step 10", or "set SH010_COMP and SH020_COMP to in progress".

You need the right to create or change those records.

## archive | Archive and restore
also: delete a shot, remove a task, archived shots, bring back, undo archive, trash, deleted by mistake
open: /shots Shots

Nothing is deleted at once: it is archived, and can come back.

1. On **Shots**, **Assets**, **Tasks**, **Versions** and the other lists, press **Archive** on the row. A shot's tasks, versions and time logs are archived with it.
2. To see archived records, set the list's Show menu to **Archived**.
3. Press **Restore** there. What was archived with it comes back too.

## export | Export a list
also: download csv, excel, spreadsheet, save the task list, export shots
open: /tasks Tasks

1. Open the list, such as **Tasks** or **Shots**.
2. Set the search and filters you want.
3. Press **Export**. A CSV file is downloaded, which Excel and other spreadsheets open.

## switch-project | Switch to another project
also: change project, change show, choose the project, toolbar project, other show
open: /projects Projects

1. Press the project's name in the toolbar at the top of the page.
2. Search for the project, or pick it from the list.

Production pages such as **My Work**, **Shots** and **Tasks** then show that project.

## no-project | Why you don't see a project or record
also: project missing, can't see my project, can't see a shot, nothing is shown, no access, not a member, page is empty
open: /projects Projects

- The toolbar: pages show only the project chosen there. Check it first.
- Membership: you see a project only when you are a member of it. A coordinator adds you on the project's **Members** tab.
- Your department or show: a member bound to one sees only its records.
- Filters: a search or filter may hide it. Clear them.
- Archived records: set the list's Show menu to **Archived**.

## add-member | Add or remove people on a project
also: give access to a project, project members, take someone off a project, remove a person, bind to a department
needs: project.update
open: /projects Projects

1. Open **Projects** in the sidebar, open the project and go to its **Members** tab.
2. Choose the person under **Add a member**, and their role.
3. Choose who they work for: the studio, the client or a vendor. Then press **Add member**.

Set a person's **Department** in the table to limit them to its work. To take someone off, press **Remove**: they lose access at once, and their assigned tasks stay as they are. A person needs a login before they can be added.
