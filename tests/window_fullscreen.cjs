const {app, BrowserWindow, WebContentsView, session} = require("electron");
const {pathToFileURL} = require("node:url");

app.whenReady().then(async () => {
    const player = new BrowserWindow({width:1120, height:680, useContentSize:true, disableHtmlFullscreenWindowResize:true});
    const view = new WebContentsView();
    player.contentView.addChildView(view);
    view.setBounds({x:0,y:0,width:1120,height:680});
    const page = view.webContents;
    const url = pathToFileURL(process.env.ORBIX_TEST_VIDEO);
    await page.loadFile(require("node:path").join(__dirname, "window_player.html"));
    await page.executeJavaScript(`
        const movie = document.querySelector("video");
        movie.src = ${JSON.stringify(url.href)};
        movie.muted = true;
        movie.loop = true;
        movie.controls = false;
        movie.style = "position:fixed;left:10px;top:10px;width:800px;height:450px";
        window.addEventListener("keydown", event => {
            if (event.key.toLowerCase() !== "f") return;
            if (document.fullscreenElement) document.exitFullscreen();
            else movie.requestFullscreen();
        });
        movie.play()
    `, true);
    session.defaultSession.setDisplayMediaRequestHandler((request, respond) => {
        respond({video:page.mainFrame});
    });
    const picker = new BrowserWindow({width:600, height:540});
    const web = picker.webContents;
    await web.loadURL(process.argv.at(-1));
    await web.executeJavaScript(`new Promise(ok => {
        const timer = setInterval(() => {
            if (button.disabled) return;
            clearInterval(timer);
            ok(true);
        }, 20);
    })`);
    await web.executeJavaScript("button.click()", true);
    picker.hide();
    player.focus();
    process.stdin.on("data", async command => {
        if (command.toString() === "f") {
            page.sendInputEvent({type:"keyDown", keyCode:"F"});
            page.sendInputEvent({type:"keyUp", keyCode:"F"});
        }
        await new Promise(r => setTimeout(r, 120));
        const full = await page.executeJavaScript("document.fullscreenElement === movie");
        // Xvfb has no window manager to resize fullscreen windows.
        player.setContentSize(...(full ? [1920,1080] : [1120,680]));
        view.setBounds({x:0,y:0,width:full ? 1920 : 1120,height:full ? 1080 : 680});
        console.log(JSON.stringify({full, playing:await page.executeJavaScript("!movie.paused")}));
    });
    process.stdin.on("end", () => app.quit());
}).catch(error => { console.error(error); app.exit(1); });
