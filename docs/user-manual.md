# User manual

tempdesk gives you desktops in your browser that you throw away when you are done. Each desk has:

- a browser (Firefox, already open; Brave is in the start menu), both with an ad blocker;
- LibreOffice;
- an AI agent that can use the desk for you.

Nothing you do in a desk is kept after it ends: not its files, not its browser history.

tempdesk is reachable only through its own WireGuard tunnel, and you sign in with a password and an
authenticator app.

## Join

An admin sends you two things over a channel you both trust:

- a **WireGuard configuration** file (`.conf`, or a QR code);
- an **invitation link** to `https://auth.<domain>/…`.

1. Install WireGuard (<https://www.wireguard.com/install/>) and import the configuration. Turn the tunnel
   on. It only carries traffic to tempdesk; the rest of your traffic is unchanged.
2. Open the invitation link. Enter your name and choose a password (twice). Your username is set by the
   invitation.

   ![Enrollment](images/user-enroll.png)

3. Scan the QR code with an authenticator app (for example Aegis, Google Authenticator or 1Password) and
   type the 6-digit code it shows.

   ![Authenticator setup](images/user-enroll-totp.png)

4. You arrive on your **homepage**. Its tiles are **desks** (your desktops) and **vpn** (your WireGuard
   devices).

   ![Homepage](images/user-home.png)

## Sign in

With the tunnel on, open `https://desks.<domain>/` (or the homepage `https://auth.<domain>/`). Enter
your username and password, then the code from your authenticator app.

![Sign in](images/user-login.png)

If you lose your password or your authenticator, ask an admin for a recovery link.

## Start a desk

The **desks board** shows every slot of the installation: who holds each one, its kind, how long it has
been running, and when it will end if nobody uses it.

![The desks board](images/user-board.png)

- In a free slot, choose **Start normal desk** or **Start private desk**:
  - a **normal** desk goes to the internet directly;
  - a **private** desk sends everything through **Tor**, so the sites you visit don't see your address.
    Some sites are slower or refuse Tor.
- The desk is ready in a few seconds.

  ![A desk running](images/user-board-running.png)

- You can have **two desks** at a time, of any kind. When every slot is taken, the board says so: wait
  until someone frees one.

  ![All desks in use](images/user-board-full.png)

Press **Open** on your desk to use it.

## Use a desk

![A desk](images/user-session.png)

- The desk fills the browser tab. Use it as any desktop: the start button with the logo at the bottom
  left, the windows in the taskbar, the clock on the right.
- **The AI agent** (Interpreter) is open when the desk starts. Describe a task in its window. It can use
  the browser, the files and the office apps of the desk, and it works without asking for permission:
  the desk is yours alone and is thrown away. You can watch it, stop it, or take over at any time.
  For research it has a set of OSINT skills: it can search and archive web pages, pull YouTube
  transcripts, news, domain and company records, social media posts, papers, flights, check photo and
  document metadata, and geolocate images. It puts each task in its own folder on the desktop, with
  notes, a cited report and an evidence log with hashes. Send the folder out before the desk ends.
  It works on its own until the task is done. On a private desk some sites refuse Tor or show a check:
  the agent clicks a Cloudflare "Verify you are human" box itself (you may see the pointer move in its
  own Brave window or in Firefox), then tries an official onion address, an archived copy or another source,
  and lists in its report any page it could not reach.

  ![The agent at work](images/user-agent.png)

- **Copy and paste into the desk.** Press the clipboard button in the toolbar, paste your text, and choose
  *Send to desk*. Then paste inside the desk.
- **Full screen.** Use the toolbar button.
- The mouse's back and forward buttons act inside the desk's browser. Closing or reloading the tab asks
  for confirmation first.
- Closing the tab does not end the desk: open it again from the board. A desk without an open tab ends
  after the **idle time** shown on the board (15 minutes unless an admin changed it).
- To keep something, send it out before the desk ends, for example by e-mail or to a cloud drive. Files
  stay only while the desk runs.

### AI usage

The board shows your **AI usage this hour** against the hourly limits: input tokens, cached input tokens
and output tokens. Over a limit, the agent's requests are refused until enough of the past hour has
passed. The panel says how long to wait.

## End a desk

Press **End** on the desk's card, or **End desk** in the toolbar of an open desk. The desk is deleted at once.

![Desk ended](images/user-ended.png)

A desk also ends:

- after the idle time without an open tab;
- when you sign out;
- when an admin ends it. The page then says who ended it.

## Sign out

Open the menu with your name at the top right and choose **Sign out**. It **ends all your desks** and
signs you out of every tempdesk app.

![Account menu](images/user-menu.png)

## Your WireGuard devices

You can use tempdesk from up to **three devices**. The first configuration came from an admin; add the
others yourself:

1. On the homepage, open **vpn**, then *Log in with tempdesk*. Your devices are listed under **My VPN
   peers**.

   ![My devices](images/user-devices.png)

2. Press **+** (add peer), give the device a name, and save.

   ![A new device](images/user-device-new.png)

3. Press the eye icon on the new device, then download its configuration or show its QR code. Import it
   into WireGuard on that device.

Delete a device you no longer use, for example a lost phone, from the same list.
