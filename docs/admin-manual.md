# Admin manual

Admins are the members of the group `tempdesk-admins`. Besides everything in the
[user manual](user-manual.md), they:

- invite people and manage their accounts in **authentik** (`https://auth.<domain>/`, *Admin interface*);
- create each person's first WireGuard device in **wg-portal** (`https://vpn.<domain>/`);
- end anyone's desk and set the idle time in the **desks** app;
- see the AI usage, desks, VPN devices and logins of everyone in **Grafana** (`https://usage.<domain>/`).

Everything is reachable only over the tempdesk WireGuard.

## Invite a person

Inviting takes three steps: an invitation in authentik, a WireGuard device in wg-portal, and sending both
to the person.

### 1. The invitation (authentik)

1. On the homepage, open the user menu at the top right and choose **Admin interface**. Then go to
   **Directory → Invitations** and press **Create**.

   ![Invitations](images/admin-invitations.png)

2. Fill in:
   - **Invitation Name**: anything (lowercase), for example `maria`;
   - **Expires**: when the link stops working;
   - **Flow**: `tempdesk-enrollment`;
   - **Single use**: on;
   - **Custom attributes**: `{"username": "maria"}`. This fixes the person's username.

   ![A new invitation](images/admin-invitation-new.png)

3. Save. Open the invitation and copy its link, which looks like
   `https://auth.<domain>/if/flow/tempdesk-enrollment/?itoken=…`.

### 2. The first WireGuard device (wg-portal)

1. Open **vpn** from the homepage and choose *Log in with tempdesk*.
2. Go to **Users**, press **+** (add user), and fill in:
   - **Identifier**: the **same username** as in the invitation;
   - **Firstname**: their name;
   - **Password**: any long random text. It is never used, because people log in through tempdesk.

   Save.

   ![Add the user in wg-portal](images/admin-wg-user.png)

3. Go to **Interfaces → wg-tempdesk** and press the add-peer button. Wait until the dialog has filled in
   the keys. Then set **Display Name** (for example `maria-laptop`) and **Linked User** (the username),
   and save.

   ![Add the person's first device](images/admin-wg-peer.png)

4. Press the eye icon of the new peer, then **Download configuration** (or show the QR code).

   ![Download the configuration](images/admin-wg-download.png)

### 3. Send both

Send the `.conf` file and the invitation link to the person over a channel you trust. The link works
only through the tunnel, so the configuration has to arrive first. The person then follows
[Join](user-manual.md#join). They can add two more devices themselves (three in total, including the one
you made).

To make someone an admin, add them to the group **tempdesk-admins**: *Directory → Users → the user →
Groups*. That makes them an admin in authentik, wg-portal, desks and Grafana.

## Manage accounts (authentik)

**Directory → Users** lists everyone. Open a user to manage them.

![Users](images/admin-users.png)

![A user](images/admin-user.png)

| Task | How |
|---|---|
| Disable an account | **Deactivate** on the user. They can't sign in anymore. Their desks end at the latest after the idle time; end them now from the desks board. To remove their network access too, delete their peers in wg-portal (*Users → the user*) |
| Enable it again | **Activate** |
| Forgotten password | **Create recovery link** on the user, and send it. The person sets a new password and confirms with their authenticator |
| Lost authenticator | Delete the user's TOTP device (*Credentials / Tokens*), then create a recovery link. The person sets a new password and a new authenticator |
| Delete an account | **Delete** on the user, and their user in wg-portal |

Accounts have no e-mail address: everything goes through links that you send.

## Desks

Admins see an **End** button on every desk, not only their own. Ending someone else's desk asks for
confirmation first, and the person is told that you ended it.

![The board as an admin](images/admin-board.png)

![Confirm](images/admin-confirm.png)

**Settings** (in the desks app's top bar) sets the **idle time**: how long a desk without an open tab
keeps running. A change applies to the desks already running. The page also shows the values fixed at
install time: the number of slots, the desks per person, and the AI limits.

![Settings](images/admin-settings.png)

## AI usage

**usage** on the homepage opens Grafana with the dashboard *LLM tokens per user per hour*: input, cached
input and output tokens per person. The hourly limits are set at install time
([architecture.md](architecture.md#llm-gateway)).

The other dashboards, in the same *tempdesk* folder: *Desks* (desks open per person, refused starts, and
each desk's CPU, memory, swap and internet traffic), *VPN* (each person's devices, online or not, and their
traffic), *Logins per person* (sign-ins and failed sign-ins), *Platform* (the machine, its services and
their errors). Data is kept 90 days ([architecture.md](architecture.md#metrics)).

![AI usage](images/admin-usage.png)

## Break-glass access

If no admin can sign in, whoever holds the installation's `platform.env` can use the local accounts
listed in [operations.md](operations.md#secrets). For example, they can create a recovery link as
`akadmin` in authentik.
