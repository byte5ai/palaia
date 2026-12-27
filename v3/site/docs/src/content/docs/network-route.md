---
title: Choose how palaia reaches the internet
description: Send palaia, its add-ons and the AI tools on your server through a proxy or an exit node of your Tailscale network, for all of them or one by one, and check that each one really uses it.
---

palaia connects to the internet for many things: checking for updates,
loading the add-on catalogue, your messengers and webhooks, the add-ons
themselves and the AI tools on your server. Normally all of that uses this
server's own connection, and most servers need nothing else.

Under **Settings › Network route** you can send that traffic another way:

- through a **proxy**, for a company network that only lets traffic out
  through one;
- through a **Tailscale exit node**, a device in your Tailscale network that
  forwards the traffic, for example a router at home or in the office. Use
  it for services that refuse or limit requests from data centres, or to
  leave from a fixed, known address.

You choose one route for the whole server and, where you need it, another
one for a single part of palaia.

![The Network route page in Settings with Proxy chosen as the server-wide route and the field for the proxy address below](./images/network-route.webp)

## Choose a route

Under **Server-wide route** pick one of three:

| Route | What happens |
|---|---|
| This server's own connection | palaia connects the way this server does (the default). |
| Proxy | Everything goes through the proxy you name. |
| Tailscale exit node | palaia joins your Tailscale network as a device of its own and sends the traffic through the exit node you name. |

On this server's own connection, palaia keeps using a proxy that is set
in its own environment (`HTTPS_PROXY`).

Then fill in what the route needs and press **Save**. palaia applies it
right away: add-ons that change their route restart once.

### A proxy

- **Proxy address** starts with `http://` or `socks5://`, followed by the
  host and port, such as `http://proxy.example.com:3128`. Put no user name or
  password in the address.
- **User name** and **Password** only if the proxy asks for them. palaia
  keeps the password in its secret store and never shows it again; type a
  new one to replace it, or click the trash button (**Remove password**).
- The password belongs to the proxy address and user name you saved it with;
  palaia never sends it to another proxy. When you change either of them,
  the page clears a password you have typed and asks for it again, or you
  choose to go on without one. So change the address first, then type the
  password.

### A Tailscale exit node

- **Exit node** is the device's name or its Tailscale IP address. Allow it as
  an exit node in the Tailscale admin console first.
- **Tailscale auth key**: create one in the Tailscale admin console under
  **Settings › Keys**. palaia needs it once, to join your network, and keeps
  it in its secret store.
- The auth key belongs to the exit node you saved it with. When you change the
  exit node, the page clears a key you have typed and asks for it again, or
  you choose to go on without one.

palaia's own device in your network forwards only palaia's traffic. The
server itself, and Tailscale if it runs on the server, keep their own
routes.

## A different route for one part

Under **Route per component** every part of palaia has its own row:

- **palaia** itself: updates, the add-on catalogue, messengers, webhooks,
  agent targets, connected servers and sign-ins;
- each **AI tool** on your server, including its sign-in and its installer;
- each installed **add-on**.

Each one uses the server-wide route unless you pick **Own connection**,
**Proxy** or **Exit node** for it. There is one proxy and one exit node per
server; a row only chooses which of them it uses. That way you can, for
example, keep palaia on its own connection and send only one AI tool through
the exit node.

## What always stays direct

Addresses in your own networks never go through the route: the server
itself, your home or office network and your Tailscale network (addresses
from `10.x`, `172.16.x` to `172.31.x`, `192.168.x` and `100.64.x` to
`100.127.x`, the local IPv6 addresses, names without a dot such as `nas`,
and names ending in `.local`, `.lan`, `.internal`, `.home.arpa` or
`.ts.net`). A connected server or webhook in your own
network keeps working as before.

## Check that it works

**Route status** at the top of the page shows the proxy and the exit node:
whether palaia can reach them and which address palaia leaves through.
**Check now** tries again right away.

Each row under **Route per component** says how that part is doing:

| Status | Meaning |
|---|---|
| Works | Its traffic goes through the route; the row shows the address it leaves through. |
| Failing | The route is set, but it does not work right now. The row says why. |
| Not checked yet | palaia has not checked this part yet. |
| No traffic through the route yet | The route is set, but the part has not connected to anything since. |
| Ignores the route | It ran since the route was set, but none of its traffic went through it. Also shown for an add-on that does not use proxy settings: on a route it has no internet access. |
| Not enforced on this server | This server cannot hold it to the route, so it could still connect directly. |

A part that is set to a proxy or an exit node never falls back to this
server's own connection. If the route does not work, that part stays offline
until it does, and the page says so. That also holds for an add-on you start
yourself with Docker: it stays offline until palaia has put it on its route,
within about a minute.

An AI tool is held to its route: it can only connect to the route and to
palaia itself. That needs a Linux kernel 6.7 or newer; on an older one its
row says **Not enforced on this server**.

**Settings › AI tools** shows this for each tool as well, and says when a
tool's route does not work.

## If palaia asks for the password again

palaia takes over the proxy password and the Tailscale auth key of an earlier
version once, at the first start after the update. If you go back to the
earlier version, change one of them there and update again, or if you used a
test version, palaia can't tell which address it belongs to. It then doesn't
use it, and the page says **Enter the proxy password again** or **Enter the
Tailscale auth key again**. Enter it for the address shown, or choose to go
on without one.

A backup keeps both together with their address. If you restore it with an
earlier version of palaia, that version finds neither of them; enter them
there again.

## Let your AI change the route

Your AI app can read and change the route with the settings tools, the same
way as every other setting (see [Let your AI manage palaia](/manage-palaia/)):
ask it, for example, "send the AI tools on my palaia server through the
proxy". It sets the proxy password and the Tailscale auth key as secrets,
never as a setting, so they never appear in a reply.

Before it changes the proxy address, the user name or the exit node, it
removes the password or key saved for the old one and then saves the new one.
If somebody else changed the route in the meantime, neither the dashboard
page nor your AI saves or removes anything; the page shows you the current
settings first.

## What the route does not cover

- **Downloading add-ons and updates.** Docker downloads them itself and
  follows Docker's own proxy setting, not this one.
- **Installing palaia.** The install command runs before palaia does.
- **The server's own traffic.** Programs on the server that palaia did not
  start keep the server's connection.
- **Programs for connected servers.** A connected server that palaia starts
  as a program on the server gets the route's proxy settings, but palaia
  cannot hold it to them: a program that ignores them connects directly.

## The browser add-on

The [browser](/marketplace/#the-browser) used to have its own route setting.
It now follows this page like every other add-on. A route you had set there
moved here once: the browser's row under **Route per component** shows it,
and its proxy or exit node filled the fields above if they were still empty.
The browser's former device in your Tailscale network is no longer used; you
can remove it in the Tailscale admin console.
