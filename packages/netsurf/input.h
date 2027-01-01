// SPDX-License-Identifier: GPL-2.0-only
// One focused field on the framebuffer frontend's single toplevel.
#include <sys/socket.h>
#include <sys/un.h>

#include <libutf8proc/utf8proc.h>

enum
{
    limit = 16384,
    context = 1,
    staged = 2,
    proposal = 4,
    candidate = 5,
    accepted = 6,
    refresh = 8
};

// The native IME v3 wire format is independent of the window ioctl ABI.
// Send empty context. The engine needs the rectangle, never page contents.
struct packet
{
    uint32_t version, window;
    uint64_t field;
    uint32_t sequence, size, serial, kind;
};

struct response
{
    struct packet tag;
    uint32_t taken, chinese, rows, selection;
    char insert[512], spelling[256], choices[7][145], padding;
};

struct request
{
    struct packet tag;
    uint32_t context_info[4];
    char surrounding[1536];
};

_Static_assert(sizeof(struct request) == 1584 && sizeof(struct response) == 1832, "IME v3");

static struct
{
    int fd;
    uint32_t pid, sequence, pending, dispatch;
    uint64_t field;
    int64_t retry;
    void* owner;
    bool secret;
    struct nw_rectangle caret;
    struct response reply;
    size_t used;
    char preedit[256], delivery[limit + 1];
} editor = {.fd = -1};

static bool valid(const char* text, size_t n)
{
    while (n)
    {
        utf8proc_int32_t ch;
        utf8proc_ssize_t count = utf8proc_iterate((const uint8_t*)text, n, &ch);
        if (count <= 0 || !ch)
        {
            return false;
        }
        text += count;
        n -= count;
    }
    return true;
}

void native_copy(const char* text, size_t size)
{
    if (!win.focus || !win.press || !size || size > limit || !valid(text, size))
    {
        return;
    }
    struct nw_clipboard put = {
        .size = sizeof(put),
        .serial = win.press,
        .length = size,
        .data = (uintptr_t)text,
        .type = "text/plain;charset=utf-8"
    };
    ioctl(win.fd, NW_IOC_SET_CLIPBOARD, &put);
}

static void paste(void)
{
    struct nw_clipboard get = {.size = sizeof(get)};
    if (!win.focus || !editor.owner || ioctl(win.fd, NW_IOC_GET_CLIPBOARD, &get) || !get.length || get.length > limit)
    {
        return;
    }
    if (strcmp(get.type, "text/plain;charset=utf-8") && strcmp(get.type, "text/plain")
        && strcmp(get.type, "UTF8_STRING"))
    {
        return;
    }
    uint32_t item = get.item, length = get.length;
    char bytes[limit];
    get.data = (uintptr_t)bytes;
    if (!ioctl(win.fd, NW_IOC_GET_CLIPBOARD, &get) && get.item == item && get.length == length && valid(bytes, length))
    {
        memcpy(editor.delivery, bytes, length);
        editor.delivery[length] = 0;
    }
}

const char* native_take(void)
{
    static char text[limit + 1];
    if (!editor.delivery[0])
    {
        return NULL;
    }
    strcpy(text, editor.delivery);
    editor.delivery[0] = 0;
    return text;
}

static bool operation(unsigned action)
{
    struct nw_text_field call = {.size = sizeof(call), .window = win.id, .field = editor.field, .action = action};
    if (action == NW_FIELD_CHECK)
    {
        call.peer_pid = editor.pid;
    }
    if (action == NW_FIELD_BEGIN || action == NW_FIELD_UPDATE)
    {
        call.caret = editor.caret;
    }
    if (ioctl(win.fd, NW_IOC_SET_TEXT_FIELD, &call))
    {
        return false;
    }
    if (action == NW_FIELD_BEGIN)
    {
        editor.field = call.field;
    }
    return true;
}

static void detach(void)
{
    if (editor.fd >= 0)
    {
        close(editor.fd);
    }
    editor.fd = -1;
    editor.used = 0;
}

static void retire(void)
{
    if (editor.field)
    {
        operation(NW_FIELD_END);
    }
    detach();
    editor.field = editor.pending = editor.dispatch = editor.sequence = 0;
    if (editor.preedit[0])
    {
        win.full = true;
    }
    editor.preedit[0] = 0;
    editor.retry = 0;
}

void native_field(void* owner, bool secret, int x, int y, int height)
{
    if (owner != editor.owner || secret != editor.secret)
    {
        retire();
        editor.owner = owner;
        editor.secret = secret;
    }
    struct nw_rectangle r = {x < 0 ? 0 : x, y < 0 ? 0 : y, 1, height < 0 ? 0 : height};
    if (memcmp(&editor.caret, &r, sizeof(r)))
    {
        editor.caret = r;
        if (editor.field && !operation(NW_FIELD_UPDATE))
        {
            retire();
        }
    }
}

static bool send_request(uint32_t kind, uint32_t serial)
{
    if (editor.fd < 0 || !operation(NW_FIELD_CHECK))
    {
        return false;
    }
    struct request req = {.tag = {3, win.id, editor.field, ++editor.sequence, sizeof(req), serial, kind}};
    return send(editor.fd, &req, sizeof(req), MSG_NOSIGNAL) == sizeof(req);
}

// Start only after the event queue is drained, so a focus or button in
// the same batch cannot accidentally bind a new field to the old owner.
static bool eligible(void)
{
    return win.focus && !win.buttons && editor.owner && !editor.secret;
}

static void connect_engine(void)
{
    if (!eligible() || editor.fd >= 0 || editor.field || ticks() < editor.retry)
    {
        return;
    }
    editor.retry = ticks() + 1000;
    const char* dir = getenv("XDG_RUNTIME_DIR");
    struct sockaddr_un addr = {.sun_family = AF_UNIX};
    if (!dir || *dir != '/'
        || snprintf(addr.sun_path, sizeof(addr.sun_path), "%s/ime.sock", dir) >= (int)sizeof(addr.sun_path))
    {
        return;
    }
    editor.fd = socket(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (editor.fd >= 0 && connect(editor.fd, (struct sockaddr*)&addr, sizeof(addr)) && errno != EINPROGRESS)
    {
        detach();
    }
}

static bool bind_engine(void)
{
    char ready;
    struct ucred peer;
    socklen_t len = sizeof(peer);
    if (read(editor.fd, &ready, 1) != 1 || ready != 'R' || getsockopt(editor.fd, SOL_SOCKET, SO_PEERCRED, &peer, &len)
        || len != sizeof(peer) || peer.uid != geteuid() || peer.pid <= 0)
    {
        return false;
    }
    editor.pid = peer.pid;
    return operation(NW_FIELD_BEGIN) && send_request(context, 0);
}

static void apply_edit(void)
{
    strcpy(editor.delivery, editor.reply.insert);
    strcpy(editor.preedit, editor.reply.spelling);
    win.full = true;
}

static bool receive_edit(void)
{
    if (!editor.field)
    {
        return bind_engine();
    }
    struct response* r = &editor.reply;
    ssize_t n = read(editor.fd, (char*)r + editor.used, sizeof(*r) - editor.used);
    if (n < 0 && (errno == EINTR || errno == EAGAIN))
    {
        return true;
    }
    if (n <= 0)
    {
        return false;
    }
    editor.used += n;
    if (editor.used < sizeof(*r))
    {
        return true;
    }
    editor.used = 0;
    struct packet* p = &r->tag;
    if (p->version != 3 || p->size != sizeof(*r) || p->field != editor.field || p->window != win.id || !p->serial
        || r->taken > 1 || r->chinese > 1 || r->rows > 7 || r->padding || r->insert[511] || r->spelling[255]
        || !valid(r->insert, strlen(r->insert)) || !valid(r->spelling, strlen(r->spelling))
        || !operation(NW_FIELD_CHECK))
    {
        return false;
    }
    if (p->sequence != editor.sequence)
    {
        return p->sequence && p->sequence + 1 == editor.sequence;
    }
    if (p->kind == candidate)
    {
        apply_edit();
        return send_request(accepted, p->serial);
    }
    if (p->kind != proposal || !send_request(staged, p->serial))
    {
        return false;
    }
    editor.pending = p->serial;
    return true;
}

static bool decision(const struct nw_event* e)
{
    bool consume = e->type == NW_EVENT_KEY_CONSUMED;
    if (!e->field)
    {
        return !consume;
    }
    if (e->field != editor.field)
    {
        return false;
    }
    if (!e->values[2] && !consume)
    {
        retire();
        return true;
    }
    if (e->values[2] != (consume ? NW_KEY_CONSUME : NW_KEY_FORWARD) || (editor.pending && editor.pending != e->serial)
        || (consume && !editor.pending))
    {
        retire();
        return false;
    }
    if (editor.pending)
    {
        if (consume || !editor.reply.taken)
        {
            apply_edit();
        }
        editor.pending = 0;
    }
    editor.dispatch = e->serial;
    return !consume;
}

static void acknowledge_key(void)
{
    if (!editor.dispatch)
    {
        return;
    }
    struct nw_return_key ack =
        {.size = sizeof(ack), .serial = editor.dispatch, .field = editor.field, .action = NW_KEY_DISPATCHED};
    editor.dispatch = 0;
    if (!send_request(context, ack.serial) || ioctl(win.fd, NW_IOC_RETURN_KEY, &ack))
    {
        retire();
    }
}
