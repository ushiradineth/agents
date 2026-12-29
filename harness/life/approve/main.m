#import <AppKit/AppKit.h>
#import <LocalAuthentication/LocalAuthentication.h>
#import <CommonCrypto/CommonDigest.h>
#include <sys/file.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <time.h>
#include <signal.h>
#include <unistd.h>
#include <errno.h>
#include <limits.h>

static _Noreturn void finish(NSString *result, BOOL approved) {
    NSData *line = [[result stringByAppendingString:@"\n"] dataUsingEncoding:NSUTF8StringEncoding];
    const char *p = line.bytes;
    size_t left = line.length;
    while (left) {
        ssize_t n = write(STDOUT_FILENO, p, left);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) _exit(1);
        p += n; left -= n;
    }
    _exit(approved ? 0 : 1);
}
static void interrupted(int signalNumber) {
    const char *message = signalNumber == SIGALRM ? "refused timeout\n" : "refused closed\n";
    ssize_t ignored = write(STDOUT_FILENO, message, strlen(message));
    (void)ignored;
    _exit(1);
}
static double now(void) {
    return (double)clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW) / 1e9;
}
static BOOL string(id value) { return [value isKindOfClass:NSString.class]; }
static BOOL keys(NSDictionary *object, NSArray *allowed) {
    for (id key in object) if (![allowed containsObject:key]) return NO;
    return YES;
}
static void whitespace(NSString *s, NSUInteger *i) {
    while (*i < s.length && [@" \t\r\n" rangeOfString:[s substringWithRange:NSMakeRange(*i, 1)]].location != NSNotFound) (*i)++;
}
static NSString *quoted(NSString *s, NSUInteger *i) {
    NSUInteger start = (*i)++;
    while (*i < s.length) {
        unichar c = [s characterAtIndex:(*i)++];
        if (c < 0x20) return nil;
        if (c == '\\' && *i < s.length) (*i)++;
        else if (c == '"') {
            NSData *token = [[s substringWithRange:NSMakeRange(start, *i - start)] dataUsingEncoding:NSUTF8StringEncoding];
            return [NSJSONSerialization JSONObjectWithData:token options:NSJSONReadingFragmentsAllowed error:NULL];
        }
    }
    return nil;
}
// Foundation accepts trailing commas. Enforce JSON grammar and unique decoded keys before decoding.
static BOOL syntax(NSString *s, NSUInteger *i, NSUInteger depth) {
    whitespace(s, i);
    if (*i >= s.length || depth > 8) return NO;
    unichar c = [s characterAtIndex:*i];
    if (c == '"') return quoted(s, i) != nil;
    if (c == '{' || c == '[') {
        BOOL object = c == '{'; unichar close = object ? '}' : ']';
        NSMutableSet *seen = [NSMutableSet set];
        (*i)++; whitespace(s, i);
        if (*i < s.length && [s characterAtIndex:*i] == close) { (*i)++; return YES; }
        for (;;) {
            if (object) {
                if (*i >= s.length || [s characterAtIndex:*i] != '"') return NO;
                NSString *key = quoted(s, i);
                if (!key || [seen containsObject:key]) return NO;
                [seen addObject:key]; whitespace(s, i);
                if (*i >= s.length || [s characterAtIndex:(*i)++] != ':') return NO;
            }
            if (!syntax(s, i, depth + 1)) return NO;
            whitespace(s, i);
            if (*i >= s.length) return NO;
            c = [s characterAtIndex:(*i)++];
            if (c == close) return YES;
            if (c != ',') return NO;
            whitespace(s, i);
        }
    }
    NSUInteger start = *i;
    while (*i < s.length && [@",]} \t\r\n" rangeOfString:[s substringWithRange:NSMakeRange(*i, 1)]].location == NSNotFound) (*i)++;
    NSString *token = [s substringWithRange:NSMakeRange(start, *i - start)];
    return [token rangeOfString:@"\\A(?:true|false|null|-?(?:0|[1-9][0-9]*)(?:\\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)\\z"
        options:NSRegularExpressionSearch].location != NSNotFound;
}
static NSDictionary *validate(NSData *data) {
    NSString *json = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
    if (!json) return nil;
    NSUInteger position = 0;
    if (!syntax(json, &position, 0)) return nil;
    whitespace(json, &position);
    if (position != json.length) return nil;
    id a = [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
    if (![a isKindOfClass:NSDictionary.class] ||
        !keys(a, @[@"version", @"nonce", @"title", @"fields", @"columns", @"rows"])) return nil;
    id version = a[@"version"];
    if (![version isKindOfClass:NSNumber.class] || CFGetTypeID((__bridge CFTypeRef)version) == CFBooleanGetTypeID() ||
        CFNumberIsFloatType((__bridge CFNumberRef)version) ||
        ![version isEqualToNumber:@1] || !string(a[@"nonce"]) ||
        [a[@"nonce"] rangeOfString:@"\\A[0-9a-fA-F]{32}\\z" options:NSRegularExpressionSearch].location == NSNotFound ||
        !string(a[@"title"]) || ![a[@"title"] length]) return nil;
    id fields = a[@"fields"];
    if (![fields isKindOfClass:NSArray.class] || [fields count] > 40) return nil;
    for (id f in fields) if (![f isKindOfClass:NSDictionary.class] ||
        !keys(f, @[@"label", @"value"]) || !string(f[@"label"]) || !string(f[@"value"])) return nil;
    id columns = a[@"columns"], rows = a[@"rows"];
    if ((columns != nil) != (rows != nil)) return nil;
    if (columns) {
        if (![columns isKindOfClass:NSArray.class] || ![rows isKindOfClass:NSArray.class] || [rows count] > 20) return nil;
        for (id c in columns) if (!string(c)) return nil;
        for (id row in rows) {
            if (![row isKindOfClass:NSArray.class] || [row count] != [columns count]) return nil;
            for (id cell in row) if (!string(cell)) return nil;
        }
    }
    return a;
}
static NSString *visible(NSString *s) {
    NSMutableString *out = [NSMutableString stringWithString:@"\""];
    NSCharacterSet *controls = NSCharacterSet.controlCharacterSet;
    NSCharacterSet *spaces = NSCharacterSet.whitespaceAndNewlineCharacterSet;
    NSCharacterSet *marks = NSCharacterSet.nonBaseCharacterSet;
    for (NSUInteger i = 0; i < s.length; i++) {
        UTF32Char c = [s characterAtIndex:i];
        if (CFStringIsSurrogateHighCharacter(c) && i + 1 < s.length)
            c = CFStringGetLongCharacterForSurrogatePair(c, [s characterAtIndex:++i]);
        BOOL hidden = [controls longCharacterIsMember:c] || [marks longCharacterIsMember:c] ||
            (c != ' ' && [spaces longCharacterIsMember:c]) || [NSCharacterSet.illegalCharacterSet longCharacterIsMember:c] ||
            (c >= 0x115F && c <= 0x1160) || (c >= 0x17B4 && c <= 0x17B5) ||
            (c >= 0x180B && c <= 0x180F) || (c >= 0x2060 && c <= 0x206F) || c == 0x2800 ||
            c == 0x3164 || c == 0xFFA0 || c == 0xFFFC || (c >= 0xFFF0 && c <= 0xFFF8) ||
            (c >= 0xE000 && c <= 0xF8FF) || (c >= 0xF0000 && c <= 0xFFFFD) ||
            (c >= 0x100000 && c <= 0x10FFFD) || c == 0x1D159 ||
            (c >= 0x1BCA0 && c <= 0x1BCA3) || (c >= 0x1D173 && c <= 0x1D17A) ||
            (c >= 0xE0000 && c <= 0xE0FFF) || c == 0x27E8 || c == 0x27E9;
        if (hidden) [out appendFormat:@"⟨U+%04X⟩", c];
        else if (c == '"' || c == '\\') [out appendFormat:@"\\%C", (unichar)c];
        else if (c <= 0xFFFF) [out appendFormat:@"%C", (unichar)c];
        else { unichar pair[2]; CFStringGetSurrogatePairForLongCharacter(c, pair); [out appendString:[NSString stringWithCharacters:pair length:2]]; }
    }
    [out appendString:@"\""];
    if ([s rangeOfString:@"\\p{Latin}" options:NSRegularExpressionSearch].location != NSNotFound &&
        [s rangeOfString:@"(?=\\p{L})\\P{Latin}" options:NSRegularExpressionSearch].location != NSNotFound)
        [out appendString:@" [mixed alphabets]"];
    return out;
}

@interface ApprovalWindow : NSWindow
@end
@implementation ApprovalWindow
- (void)sendEvent:(NSEvent *)event {
    if (event.type == NSEventTypeKeyDown &&
        ([event.charactersIgnoringModifiers isEqualToString:@"\r"] ||
         [event.charactersIgnoringModifiers isEqualToString:@"\n"] ||
         [event.charactersIgnoringModifiers isEqualToString:@"\003"])) return;
    [super sendEvent:event];
}
@end

@interface Approval : NSObject <NSApplicationDelegate, NSWindowDelegate>
@property NSWindow *window;
@property NSTextView *text;
@property NSButton *approve;
@property NSDictionary *action;
@property NSString *digest;
@property LAContext *authentication;
@property double opened, endSeen;
@end
@implementation Approval
- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    (void)notification;
    self.window = [[ApprovalWindow alloc] initWithContentRect:NSMakeRect(0, 0, 760, 560)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable
        backing:NSBackingStoreBuffered defer:NO];
    self.window.title = @"life asks to change something";
    self.window.restorable = NO;
    self.window.collectionBehavior = NSWindowCollectionBehaviorFullScreenNone;
    self.window.minSize = NSMakeSize(440, 300);
    self.window.delegate = self;
    NSView *content = self.window.contentView;
    NSScrollView *scroll = [[NSScrollView alloc] initWithFrame:NSMakeRect(20, 64, 720, 476)];
    scroll.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    scroll.hasVerticalScroller = YES;
    self.text = [[NSTextView alloc] initWithFrame:scroll.contentView.bounds];
    self.text.editable = NO; self.text.selectable = YES; self.text.richText = NO;
    self.text.automaticLinkDetectionEnabled = NO;
    self.text.font = [NSFont monospacedSystemFontOfSize:13 weight:NSFontWeightRegular];
    self.text.textContainerInset = NSMakeSize(8, 8);
    self.text.verticallyResizable = YES; self.text.horizontallyResizable = NO;
    self.text.maxSize = NSMakeSize(CGFLOAT_MAX, CGFLOAT_MAX);
    self.text.autoresizingMask = NSViewWidthSizable;
    self.text.textContainer.widthTracksTextView = YES;
    self.text.textContainer.lineBreakMode = NSLineBreakByCharWrapping;
    NSMutableString *body = [NSMutableString stringWithFormat:@"Title: %@\n", visible(self.action[@"title"])];
    NSUInteger n = 0;
    for (NSDictionary *field in self.action[@"fields"])
        [body appendFormat:@"\nField %lu\n  Label: %@\n  Value: %@\n", (unsigned long)++n, visible(field[@"label"]), visible(field[@"value"])];
    NSArray *columns = self.action[@"columns"];
    if (columns) {
        [body appendString:@"\nColumns:\n"];
        for (NSString *column in columns) [body appendFormat:@"  %@\n", visible(column)];
        n = 0;
        for (NSArray *row in self.action[@"rows"]) {
            [body appendFormat:@"\nRow %lu\n", (unsigned long)++n];
            for (NSUInteger i = 0; i < columns.count; i++)
                [body appendFormat:@"  %@: %@\n", visible(columns[i]), visible(row[i])];
        }
    }
    [body appendString:@"\n— End —\n"];
    self.text.string = body;
    scroll.documentView = self.text; [content addSubview:scroll];
    NSButton *deny = [NSButton buttonWithTitle:@"Deny" target:self action:@selector(deny:)];
    deny.frame = NSMakeRect(520, 16, 100, 32); deny.autoresizingMask = NSViewMinXMargin;
    deny.keyEquivalent = @"\033"; [content addSubview:deny];
    self.approve = [NSButton buttonWithTitle:@"Approve" target:self action:@selector(approve:)];
    self.approve.frame = NSMakeRect(632, 16, 108, 32); self.approve.autoresizingMask = NSViewMinXMargin;
    self.approve.enabled = NO; self.approve.keyEquivalent = @""; [content addSubview:self.approve];
    self.window.defaultButtonCell = nil;
    self.opened = now();
    alarm(300);
    [self.window center]; [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
    [NSTimer scheduledTimerWithTimeInterval:0.1 target:self selector:@selector(tick:) userInfo:nil repeats:YES];
}
- (void)tick:(NSTimer *)timer {
    (void)timer;
    if (now() - self.opened >= 300) { [self.authentication invalidate]; finish(@"refused timeout", NO); }
    [self.text.layoutManager ensureLayoutForTextContainer:self.text.textContainer];
    NSRect used = [self.text.layoutManager usedRectForTextContainer:self.text.textContainer];
    BOOL endVisible = self.window.visible && (self.window.occlusionState & NSWindowOcclusionStateVisible) &&
        NSMaxY(self.text.visibleRect) >= NSMaxY(used) + self.text.textContainerInset.height;
    if (endVisible && !self.endSeen) self.endSeen = now();
    self.approve.enabled = !self.authentication && self.endSeen && now() - self.endSeen >= 1;
}
- (void)approve:(id)sender {
    (void)sender;
    if (!self.approve.enabled || self.authentication) return;
    if (now() - self.opened >= 300) finish(@"refused timeout", NO);
    self.approve.enabled = NO;
    self.authentication = [LAContext new];
    self.authentication.touchIDAuthenticationAllowableReuseDuration = 0;
    NSString *reason = [@"Approve action: " stringByAppendingString:visible(self.action[@"title"])];
    [self.authentication evaluatePolicy:LAPolicyDeviceOwnerAuthentication localizedReason:reason
        reply:^(BOOL success, NSError *error) {
            (void)error;
            dispatch_async(dispatch_get_main_queue(), ^{
                if (now() - self.opened >= 300) finish(@"refused timeout", NO);
                finish(success ? [@"approved " stringByAppendingString:self.digest] : @"refused auth", success);
            });
        }];
}
- (void)deny:(id)sender { (void)sender; finish(@"refused denied", NO); }
- (void)windowWillClose:(NSNotification *)notification { (void)notification; finish(@"refused closed", NO); }
- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)sender {
    (void)sender; finish(@"refused closed", NO); return NSTerminateCancel;
}
@end

int main(int argc, const char *argv[]) {
    (void)argv;
    struct rlimit limit = {0, 0};
    if (setrlimit(RLIMIT_CORE, &limit) != 0) finish(@"refused input", NO);
    struct sigaction handler = {0}; handler.sa_handler = interrupted; sigemptyset(&handler.sa_mask);
    for (int s = 1; s < NSIG; s++)
        if (s != SIGKILL && s != SIGSTOP && sigaction(s, &handler, NULL) != 0) finish(@"refused input", NO);
    @autoreleasepool { @try {
        if (argc != 1) finish(@"refused input", NO);
        char path[PATH_MAX];
        size_t length = confstr(_CS_DARWIN_USER_TEMP_DIR, path, sizeof(path));
        if (!length || length + sizeof("life-approve.lock") > sizeof(path)) finish(@"refused input", NO);
        strlcat(path, "life-approve.lock", sizeof(path));
        int lock = open(path, O_CREAT | O_RDWR | O_NOFOLLOW | O_CLOEXEC, 0600);
        struct stat info;
        if (lock < 0 || fstat(lock, &info) || !S_ISREG(info.st_mode) || info.st_uid != getuid() ||
            info.st_nlink != 1 || (info.st_mode & 077)) finish(@"refused input", NO);
        if (flock(lock, LOCK_EX | LOCK_NB) != 0)
            finish(errno == EWOULDBLOCK ? @"refused busy" : @"refused input", NO);
        NSMutableData *input = [NSMutableData data];
        unsigned char buffer[4096];
        for (;;) {
            ssize_t count = read(STDIN_FILENO, buffer, sizeof(buffer));
            if (count < 0 && errno == EINTR) continue;
            if (count < 0) finish(@"refused input", NO);
            if (!count) break;
            if (input.length + (NSUInteger)count > 256 * 1024) finish(@"refused input", NO);
            [input appendBytes:buffer length:(NSUInteger)count];
        }
        NSDictionary *action = validate(input);
        if (!action) finish(@"refused input", NO);
        unsigned char hash[CC_SHA256_DIGEST_LENGTH]; CC_SHA256(input.bytes, (CC_LONG)input.length, hash);
        NSMutableString *digest = [NSMutableString string];
        for (NSUInteger i = 0; i < sizeof(hash); i++) [digest appendFormat:@"%02x", hash[i]];
        Approval *delegate = [Approval new]; delegate.action = action; delegate.digest = digest;
        [NSApplication sharedApplication]; [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
        NSApp.delegate = delegate; [NSApp run];
        finish(@"refused closed", NO);
    } @catch (NSException *exception) { (void)exception; finish(@"refused input", NO); } }
}
