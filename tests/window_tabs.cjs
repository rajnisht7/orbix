const {app, BrowserWindow, WebContentsView, session} = require('electron');
app.whenReady().then(async () => {
  const width = process.env.ORBIX_TEST_1080 === '1' ? 1920 : 960;
  const height = width * 9 / 16;
  const win = new BrowserWindow({width, height, useContentSize:true});
  const views = [];
  for (const color of ['red','blue']) {
    const view = new WebContentsView();
    views.push(view);
    win.contentView.addChildView(view);
    view.setBounds({x:0,y:0,width,height});
    await view.webContents.loadURL('data:text/html,'+encodeURIComponent(
      '<body style="background:'+color+'"><div style="background:yellow;width:100px;height:100px;animation:move 1s infinite linear"></div><style>@keyframes move{to{transform:translateX(85vw)}}</style>'));
  }
  const [target] = views;
  session.defaultSession.setDisplayMediaRequestHandler((request,cb) => {
    cb({video:target.webContents.mainFrame});
  });
  const picker = new BrowserWindow({width:680,height:600});
  const web = picker.webContents;
  await web.loadURL(process.argv.at(-1));
  await web.executeJavaScript(`new Promise(ok=>{let t=setInterval(()=>{if(!button.disabled){clearInterval(t);ok(true)}},50)})`);
  await web.executeJavaScript('button.click()',true);
  const pinned = await web.executeJavaScript(`new Promise(ok => {
    const timer = setInterval(() => {
      if (!track && !stopped) return;
      clearInterval(timer);
      ok(track?.getSettings().displaySurface === 'browser');
    }, 20);
  })`);
  if (!pinned) return app.exit(2);
  picker.hide();
  win.focus();
  let n=0;
  process.stdin.on("data", command => {
    if (command.toString() === "x") return target.webContents.close();
    const active = views[n++ % 2];
    active.setVisible(true);
    views[n%2].setVisible(false);
    active.webContents.focus();
    console.log('switched');
  });
  process.stdin.on("end",()=>app.quit());
}).catch(e=>{console.error(e);app.exit(1)});
