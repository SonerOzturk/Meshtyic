#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>
#import <signal.h>

@interface MeshtyicApp : NSObject <NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate, WKScriptMessageHandlerWithReply>
@property (strong) NSWindow *window;
@property (strong) WKWebView *view;
@property (strong) NSTask *server;
@property (strong) NSTimer *startupTimer;
@property (strong) NSURL *sessionDirectory;
@property (strong) NSURL *endpoint;
@property (strong) NSURL *localURL;
@property (strong) NSMapTable<WKDownload *, NSArray<NSURL *> *> *downloads;
@property BOOL quitting;
@end

@implementation MeshtyicApp

- (void)installMenu {
    NSMenu *menu = [NSMenu new];
    NSMenuItem *appItem = [NSMenuItem new];
    [menu addItem:appItem];
    NSMenu *application = [[NSMenu alloc] initWithTitle:@"Meshtyic"];
    [application addItemWithTitle:@"Meshtyic’ten Çık" action:@selector(terminate:) keyEquivalent:@"q"];
    appItem.submenu = application;
    NSMenuItem *editItem = [NSMenuItem new];
    [menu addItem:editItem];
    NSMenu *edit = [[NSMenu alloc] initWithTitle:@"Düzenle"];
    [edit addItemWithTitle:@"Kes" action:@selector(cut:) keyEquivalent:@"x"];
    [edit addItemWithTitle:@"Kopyala" action:@selector(copy:) keyEquivalent:@"c"];
    [edit addItemWithTitle:@"Yapıştır" action:@selector(paste:) keyEquivalent:@"v"];
    [edit addItemWithTitle:@"Tümünü Seç" action:@selector(selectAll:) keyEquivalent:@"a"];
    editItem.submenu = edit;
    NSApp.mainMenu = menu;
}

- (void)showStartup:(BOOL)failed {
    NSString *heading = failed ? @"Meshtyic başlatılamadı" : @"Meshtyic başlatılıyor";
    NSString *description = failed
        ? @"Kurulum ayrıntıları ~/Library/Logs/Meshtyic/meshtyic.log dosyasında."
        : @"Yerel üretim ortamı hazırlanıyor. İlk açılış birkaç dakika sürebilir.";
    NSString *progress = failed ? @"" : @"<progress aria-label='Başlatma ilerlemesi'></progress>";
    NSString *html = [NSString stringWithFormat:
        @"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
         "<style>body{background:#15111d;color:#f4edf9;font:16px system-ui;margin:0;display:grid;place-items:center;height:100vh}main{max-width:500px;padding:28px}h1{letter-spacing:-.04em}p{color:#c8b9d5}progress{width:100%%;accent-color:#bb98f0}</style>"
         "<main><h1>%@</h1><p>%@</p>%@</main>", heading, description, progress];
    [self.view loadHTMLString:html baseURL:nil];
}

- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    [self installMenu];
    self.downloads = [NSMapTable strongToStrongObjectsMapTable];
    self.window = [[NSWindow alloc]
        initWithContentRect:NSMakeRect(0, 0, 1200, 800)
        styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
        backing:NSBackingStoreBuffered defer:NO];
    self.window.title = @"Meshtyic";
    self.window.minSize = NSMakeSize(480, 520);
    self.window.releasedWhenClosed = NO;
    WKWebViewConfiguration *configuration = [WKWebViewConfiguration new];
    [configuration.userContentController addScriptMessageHandlerWithReply:self
        contentWorld:WKContentWorld.pageWorld name:@"chooseCheckpoint"];
    self.view = [[WKWebView alloc] initWithFrame:self.window.contentView.bounds configuration:configuration];
    self.view.navigationDelegate = self;
    self.view.UIDelegate = self;
    self.window.contentView = self.view;
    [self showStartup:NO];
    [self.window center];
    [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];

    NSURL *temporary = [NSURL fileURLWithPath:NSTemporaryDirectory() isDirectory:YES];
    self.sessionDirectory = [temporary URLByAppendingPathComponent:[@"Meshtyic-" stringByAppendingString:NSUUID.UUID.UUIDString] isDirectory:YES];
    if (![NSFileManager.defaultManager createDirectoryAtURL:self.sessionDirectory withIntermediateDirectories:YES attributes:nil error:NULL]) {
        [self showStartup:YES];
        return;
    }
    self.endpoint = [self.sessionDirectory URLByAppendingPathComponent:@"endpoint"];
    NSMutableDictionary *env = [NSProcessInfo.processInfo.environment mutableCopy];
    env[@"MESHTYIC_EMBEDDED"] = @"1";
    env[@"MESHTYIC_READY_FILE"] = self.endpoint.path;
    self.server = [NSTask new];
    self.server.executableURL = [NSURL fileURLWithPath:@"/bin/bash"];
    self.server.arguments = @[[NSBundle.mainBundle.resourcePath stringByAppendingPathComponent:@"launch.sh"]];
    self.server.environment = env;
    __weak typeof(self) weakSelf = self;
    self.server.terminationHandler = ^(NSTask *task) {
        dispatch_async(dispatch_get_main_queue(), ^{
            MeshtyicApp *owner = weakSelf;
            if (!owner || owner.quitting) return;
            [owner.startupTimer invalidate];
            [owner showStartup:YES];
        });
    };
    if (![self.server launchAndReturnError:nil]) {
        [self showStartup:YES];
        return;
    }
    self.startupTimer = [NSTimer scheduledTimerWithTimeInterval:0.35 target:self selector:@selector(openWhenReady:) userInfo:nil repeats:YES];
}

- (void)openWhenReady:(NSTimer *)timer {
    NSString *address = [NSString stringWithContentsOfURL:self.endpoint encoding:NSUTF8StringEncoding error:NULL];
    NSURL *url = address ? [NSURL URLWithString:address] : nil;
    if (![url.scheme isEqualToString:@"http"] || ![url.host isEqualToString:@"127.0.0.1"] || !url.port) return;
    [timer invalidate];
    self.localURL = url;
    [self.view loadRequest:[NSURLRequest requestWithURL:url]];
}

- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)sender {
    return YES;
}

- (void)applicationWillTerminate:(NSNotification *)notification {
    self.quitting = YES;
    [self.startupTimer invalidate];
    [self.view.configuration.userContentController removeScriptMessageHandlerForName:@"chooseCheckpoint"
        contentWorld:WKContentWorld.pageWorld];
    NSURL *pidFile = [self.endpoint URLByAppendingPathExtension:@"pid"];
    NSString *pidText = pidFile ? [NSString stringWithContentsOfURL:pidFile encoding:NSASCIIStringEncoding error:NULL] : nil;
    int pid = pidText.intValue;
    if (pid > 1) kill(pid, SIGTERM);
    if (self.server.running) [self.server terminate];
    if (self.sessionDirectory) [NSFileManager.defaultManager removeItemAtURL:self.sessionDirectory error:NULL];
}

- (BOOL)isLocal:(NSURL *)url {
    return self.localURL && [url.scheme isEqualToString:@"http"] &&
        [url.host isEqualToString:self.localURL.host] && [url.port isEqual:self.localURL.port];
}

- (void)userContentController:(WKUserContentController *)controller
        didReceiveScriptMessage:(WKScriptMessage *)message replyHandler:(void (^)(id, NSString *))reply {
    if (![message.name isEqualToString:@"chooseCheckpoint"] ||
        !message.frameInfo.isMainFrame || ![self isLocal:message.frameInfo.request.URL]) {
        reply(nil, @"Dosya seçicisi Meshtyic penceresinden açılabilir.");
        return;
    }
    NSOpenPanel *panel = [NSOpenPanel openPanel];
    panel.canChooseDirectories = NO;
    panel.allowsMultipleSelection = NO;
    panel.allowedFileTypes = @[@"safetensors"];
    [panel beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse result) {
        reply(result == NSModalResponseOK ? panel.URL.path : nil, nil);
    }];
}

- (void)webView:(WKWebView *)webView decidePolicyForNavigationAction:(WKNavigationAction *)action
        decisionHandler:(void (^)(WKNavigationActionPolicy))decision {
    NSURL *url = action.request.URL;
    if ([url.absoluteString isEqualToString:@"about:blank"]) {
        decision(WKNavigationActionPolicyAllow);
    } else if (![self isLocal:url]) {
        decision(WKNavigationActionPolicyCancel);
    } else {
        decision(action.shouldPerformDownload ? WKNavigationActionPolicyDownload : WKNavigationActionPolicyAllow);
    }
}

- (void)webView:(WKWebView *)webView decidePolicyForNavigationResponse:(WKNavigationResponse *)response
        decisionHandler:(void (^)(WKNavigationResponsePolicy))decision {
    decision(response.canShowMIMEType ? WKNavigationResponsePolicyAllow : WKNavigationResponsePolicyDownload);
}

- (void)webView:(WKWebView *)webView runOpenPanelWithParameters:(WKOpenPanelParameters *)parameters
        initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(NSArray<NSURL *> *))complete {
    NSOpenPanel *panel = [NSOpenPanel openPanel];
    panel.canChooseFiles = YES;
    panel.canChooseDirectories = parameters.allowsDirectories;
    panel.allowsMultipleSelection = parameters.allowsMultipleSelection;
    [panel beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse result) {
        complete(result == NSModalResponseOK ? panel.URLs : nil);
    }];
}

- (void)webView:(WKWebView *)webView navigationAction:(WKNavigationAction *)action didBecomeDownload:(WKDownload *)download {
    download.delegate = self;
}

- (void)webView:(WKWebView *)webView navigationResponse:(WKNavigationResponse *)response didBecomeDownload:(WKDownload *)download {
    download.delegate = self;
}

- (void)download:(WKDownload *)download decideDestinationUsingResponse:(NSURLResponse *)response
        suggestedFilename:(NSString *)name completionHandler:(void (^)(NSURL *))complete {
    NSSavePanel *panel = [NSSavePanel savePanel];
    panel.nameFieldStringValue = name ?: @"karakter.glb";
    [panel beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse result) {
        if (result != NSModalResponseOK || !panel.URL) {
            complete(nil);
            return;
        }
        NSURL *destination = panel.URL;
        NSURL *temporary = [destination.URLByDeletingLastPathComponent
            URLByAppendingPathComponent:[@".meshtyic-" stringByAppendingString:NSUUID.UUID.UUIDString]];
        [self.downloads setObject:@[temporary, destination] forKey:download];
        complete(temporary);
    }];
}

- (void)showSaveError:(NSError *)error {
    NSAlert *alert = error ? [NSAlert alertWithError:error] : [NSAlert new];
    if (!error) alert.messageText = @"Dosya kaydedilemedi.";
    [alert beginSheetModalForWindow:self.window completionHandler:nil];
}

- (void)downloadDidFinish:(WKDownload *)download {
    NSArray<NSURL *> *files = [self.downloads objectForKey:download];
    [self.downloads removeObjectForKey:download];
    if (!files) return;
    NSFileManager *manager = NSFileManager.defaultManager;
    NSError *error = nil;
    BOOL saved = [manager fileExistsAtPath:files[1].path]
        ? [manager replaceItemAtURL:files[1] withItemAtURL:files[0] backupItemName:nil options:0 resultingItemURL:NULL error:&error]
        : [manager moveItemAtURL:files[0] toURL:files[1] error:&error];
    if (!saved) [self showSaveError:error];
}

- (void)download:(WKDownload *)download didFailWithError:(NSError *)error resumeData:(NSData *)data {
    NSArray<NSURL *> *files = [self.downloads objectForKey:download];
    [self.downloads removeObjectForKey:download];
    if (files) [NSFileManager.defaultManager removeItemAtURL:files[0] error:NULL];
    if (error.code != NSURLErrorCancelled) [self showSaveError:error];
}

@end

int main(void) {
    @autoreleasepool {
        NSApplication *app = NSApplication.sharedApplication;
        [app setActivationPolicy:NSApplicationActivationPolicyRegular];
        __attribute__((objc_precise_lifetime)) MeshtyicApp *delegate = [MeshtyicApp new];
        app.delegate = delegate;
        [app run];
        return 0;
    }
}
