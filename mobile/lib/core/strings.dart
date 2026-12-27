/// Texts of the app. Keys and texts are the website's
/// (`frontend/messages/en.ts`), so both say the same; keys that exist only in
/// the app start with `app.`. A test compares them. Other languages: US-72.
const Map<String, String> strings = {
  'login.title': 'Sign in',
  'login.subtitle': 'Students use their roll number. Faculty and admins use their email.',
  'login.subtitleCollege': 'Sign in with your roll number and password.',
  'login.rollNumber': 'Roll number',
  'login.emailOrRoll': 'Email or roll number',
  'login.password': 'Password',
  'login.submit': 'Sign in',
  'login.failed': 'Sign in failed.',
  'login.sessionExpired': 'Your session has expired. Sign in again to continue where you left off.',
  'login.chooseCollege': 'Choose your college first.',
  'picker.find': 'Find your college',
  'picker.findHint': 'Type at least 3 letters of its name or city.',
  'picker.notYours': 'Not your college?',
  'picker.noMatch': 'No college matches. Check the spelling or ask your college for its sign-in link.',
  'picker.searching': 'Searching…',
  'picker.failed': 'Search failed.',
  'app.network': 'Cannot reach the server. Check your connection and try again.',
  'app.serverError': 'The server had a problem. Try again in a moment.',
  'app.retry': 'Try again',
  'app.stay': 'Stay signed in',
  'app.unsavedTitle': 'Sign out and lose answers?',
  'app.unsavedOne': '1 answer on this phone is not saved on the server yet. It will be lost.',
  'app.unsavedMany': '{n} answers on this phone are not saved on the server yet. They will be lost.',
  'app.signOut': 'Sign out',
  'app.showPassword': 'Show password',
  'app.hidePassword': 'Hide password',
  'app.enterIdentifier': 'Enter your roll number or email.',
  'app.enterPassword': 'Enter your password.',
  'app.collegeGone': 'Your last college is not available any more. Find your college again.',
  'app.backToSignIn': 'Back to sign in',
  'app.openWebsite': 'Open the website',
  'app.openFailed': 'Could not open the website. Its address is {url}',
  'app.staffTitle': 'Use the website for now',
  'app.staffBody':
      'This version of the app is for students. Faculty and administrators can work on the website.',
  'app.passwordTitle': 'Choose a new password',
  'app.passwordBody': 'Your password was reset. Choose a new one on the website, then sign in here with it.',
  'app.hello': 'Hello, {name}',
  'app.homeBody':
      'You are signed in. Exams and results are coming to the app soon. Until then, use the website.',
  'app.loading': 'Loading',
};

String tr(String key, [Map<String, String> args = const {}]) {
  var text = strings[key] ?? key;
  args.forEach((name, value) => text = text.replaceAll('{$name}', value));
  return text;
}
