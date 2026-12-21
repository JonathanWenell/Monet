# Only the freshly deployed Windows image carries the account request.
# Windows PowerShell 5.1 runs this in the signed-in user's interactive session.
function Test-MonetNewAccount($Request, $Account, $Identity, $Computer) {
    return ($null -ne $Account -and $Account.Enabled -and
        [string]$Account.PrincipalSource -eq 'Local' -and
        $Account.SID.Value -eq $Identity.User.Value -and
        $Request.computer -eq $Computer -and $Request.user -eq $Account.Name -and
        $Identity.Name -eq "$Computer\$($Account.Name)")
}

function Set-MonetFirstPassword([string]$User, [Security.SecureString]$First, [Security.SecureString]$Second) {
    if (-not $First.Length) { return 'empty' }
    if ($First.Length -ne $Second.Length) { return 'mismatch' }
    $a = $b = [IntPtr]::Zero
    try {
        $a = [Runtime.InteropServices.Marshal]::SecureStringToGlobalAllocUnicode($First)
        $b = [Runtime.InteropServices.Marshal]::SecureStringToGlobalAllocUnicode($Second)
        for ($i = 0; $i -lt $First.Length; $i++) {
            $character = [Runtime.InteropServices.Marshal]::ReadInt16($a, 2 * $i)
            if ($character -eq 0 -or $character -ne [Runtime.InteropServices.Marshal]::ReadInt16($b, 2 * $i)) {
                return 'mismatch'
            }
        }
        # A change from the initial blank password, never an administrator reset.
        # An interrupted setup cannot overwrite a password the user already set.
        $result = [Monet.LocalPassword]::NetUserChangePassword([Environment]::MachineName, $User, '', $a)
        if ($result -eq 0) { return 'saved' }
        if ($result -eq 86) { return 'already-set' }
        return 'rejected'
    } finally {
        if ($b -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeGlobalAllocUnicode($b) }
        if ($a -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeGlobalAllocUnicode($a) }
    }
}

function Set-MonetAccountFieldVisibility($Fields, $Inactive, [IntPtr]$WindowHandle, [IntPtr]$Foreground) {
    if ($WindowHandle -eq [IntPtr]::Zero -or $WindowHandle -ne $Foreground) {
        $Fields.Visibility = 'Hidden'
        $Inactive.Visibility = 'Visible'
        return $false
    }
    $Fields.Visibility = 'Visible'
    $Inactive.Visibility = 'Collapsed'
    return $true
}

function Show-MonetAccountSetup([string]$RequestPath) {
    $request = Get-Content -LiteralPath $RequestPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $account = Get-LocalUser -SID $identity.User -ErrorAction SilentlyContinue
    if (-not (Test-MonetNewAccount $request $account $identity ([Environment]::MachineName))) {
        Write-Warning 'Windows signed in with a different account. Its password is unchanged.'
        return
    }

    Add-Type -AssemblyName PresentationFramework
    Add-Type -Namespace Monet -Name LocalPassword -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("Netapi32.dll", CharSet=System.Runtime.InteropServices.CharSet.Unicode, ExactSpelling=true)]
public static extern uint NetUserChangePassword(string domain, string user, string oldPassword, System.IntPtr newPassword);
'@
    Add-Type -Namespace Monet -Name SetupDesktop -MemberDefinition @'
private struct LastInput { public uint size, time; }
[DllImport("user32.dll")] private static extern bool GetLastInputInfo(ref LastInput input);
[DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hwnd);
[DllImport("user32.dll")] public static extern bool AllowSetForegroundWindow(uint processId);
[DllImport("user32.dll", CharSet = CharSet.Unicode)]
private static extern int GetClassName(IntPtr hwnd, System.Text.StringBuilder name, int capacity);

public static long InputTime() {
    var input = new LastInput { size = (uint)Marshal.SizeOf(typeof(LastInput)) };
    return GetLastInputInfo(ref input) ? (long)input.time : -1;
}

public static bool DesktopHasFocus() {
    var current = GetForegroundWindow();
    if (current == IntPtr.Zero) return true;
    var name = new System.Text.StringBuilder(80);
    GetClassName(current, name, name.Capacity);
    switch (name.ToString()) {
        case "WorkerW": case "Progman": case "Shell_TrayWnd": case "Shell_SecondaryTrayWnd":
            return true;
        default: return false;
    }
}
'@
    $window = [Windows.Markup.XamlReader]::Parse(@'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        Title="Monet Setup" Width="482" SizeToContent="Height" ResizeMode="NoResize"
        WindowStartupLocation="CenterScreen" Background="#F8F6EF" Foreground="#213E3B"
        FontFamily="Segoe UI" FontSize="15" Topmost="True" UseLayoutRounding="True">
    <StackPanel Margin="32,26,32,28">
        <TextBlock Name="Account" Foreground="#38685E" FontWeight="SemiBold"/>
        <TextBlock Text="Set a Windows password" FontFamily="Georgia" FontSize="30" Margin="0,10,0,10"/>
        <TextBlock Text="Use it to sign in when you switch to Windows for games. Your Monet password stays separate." TextWrapping="Wrap" Margin="0,0,0,18"/>
        <Grid>
            <Grid.Resources>
                <Style TargetType="Button">
                    <Setter Property="Foreground" Value="White"/>
                    <Setter Property="Background" Value="#235C53"/>
                    <Setter Property="FontWeight" Value="SemiBold"/>
                    <Setter Property="BorderThickness" Value="0"/>
                    <Style.Triggers>
                        <Trigger Property="IsMouseOver" Value="True">
                            <Setter Property="Foreground" Value="#143733"/>
                        </Trigger>
                    </Style.Triggers>
                </Style>
            </Grid.Resources>
            <StackPanel Name="Fields" Visibility="Hidden">
                <Label Target="{Binding ElementName=First}" Padding="0,0,0,5">_Password</Label>
                <PasswordBox Name="First" Padding="8,6" MaxLength="127" FontSize="17" BorderBrush="#75968B"/>
                <Label Target="{Binding ElementName=Second}" Padding="0,12,0,5">_Confirm password</Label>
                <PasswordBox Name="Second" Padding="8,6" MaxLength="127" FontSize="17" BorderBrush="#75968B"/>
                <TextBlock Name="Feedback" TextWrapping="Wrap" Foreground="#983F25" Margin="0,10,0,0" MinHeight="44"/>
                <StackPanel Orientation="Horizontal" HorizontalAlignment="Right" Margin="0,8,0,0">
                    <Button Name="Skip" Content="Set later" Padding="18,9" Margin="0,0,12,0" Background="Transparent"
                            BorderBrush="#75968B" Foreground="#213E3B" BorderThickness="1" FontWeight="Normal"/>
                    <Button Name="Save" Content="Save password" Padding="22,9" IsDefault="True"/>
                </StackPanel>
            </StackPanel>
            <StackPanel Name="Inactive" VerticalAlignment="Center">
                <Button Name="Resume" Content="Click to enter your password" Padding="16,10" HorizontalAlignment="Left"/>
                <TextBlock Text="Or press Alt+Tab to switch to Monet Setup." TextWrapping="Wrap" Margin="0,12,0,0"/>
            </StackPanel>
        </Grid>
    </StackPanel>
</Window>
'@)
    $window.FindName('Account').Text = "Local account   /   $($account.Name)"
    $first = $window.FindName('First')
    $second = $window.FindName('Second')
    $feedback = $window.FindName('Feedback')
    # During first sign-in WPF can draw a caret while Explorer still owns
    # the keyboard. Only show password inputs when this HWND has foreground.
    $fields = $window.FindName('Fields')
    $inactive = $window.FindName('Inactive')
    $resume = $window.FindName('Resume')
    $handle = [Windows.Interop.WindowInteropHelper]::new($window)
    $focus = @{ Target = $first; Rendered = $false; Closed = $false }
    $fields.Add_GotKeyboardFocus({
        param($sender, $eventArgs)
        if ($eventArgs.NewFocus) { $focus.Target = $eventArgs.NewFocus }
    })
    $focusField = [Action]{
        if ($focus.Closed -or -not $focus.Rendered) { return }
        $foreground = [Monet.SetupDesktop]::GetForegroundWindow()
        $ready = Set-MonetAccountFieldVisibility $fields $inactive $handle.Handle $foreground
        if ($ready -and -not $fields.IsKeyboardFocusWithin) {
            [void][Windows.Input.Keyboard]::Focus($focus.Target)
        }
    }
    $resume.Add_Click({
        [void]$window.Activate()
        $focusField.Invoke()
    })
    $window.Add_Deactivated({
        [void]$window.Dispatcher.InvokeAsync($focusField, [Windows.Threading.DispatcherPriority]::Input)
    })
    $window.Add_Activated({
        # While we have the foreground, preserve this process's permission
        # for the shell handoff. Windows revokes it on input to another app.
        if ($startup.Elapsed.TotalSeconds -lt 30 -and $initialInput -ge 0 -and
            [Monet.SetupDesktop]::InputTime() -eq $initialInput) {
            [void][Monet.SetupDesktop]::AllowSetForegroundWindow($PID)
        }
        [void]$window.Dispatcher.InvokeAsync($focusField, [Windows.Threading.DispatcherPriority]::Input)
    })
    # Only request foreground from an idle desktop. Stop on any user
    # interaction and leave deliberate switches to another app alone.
    $initialInput = [Monet.SetupDesktop]::InputTime()
    $startup = [Diagnostics.Stopwatch]::StartNew()
    $handoff = [Windows.Threading.DispatcherTimer]::new()
    $handoff.Interval = [TimeSpan]::FromMilliseconds(350)
    $handoff.Add_Tick({
        if ($startup.Elapsed.TotalSeconds -ge 30 -or $initialInput -lt 0 -or
            [Monet.SetupDesktop]::InputTime() -ne $initialInput) {
            $handoff.Stop()
        } elseif ($window.IsEnabled -and [Monet.SetupDesktop]::DesktopHasFocus()) {
            [void][Monet.SetupDesktop]::SetForegroundWindow($handle.Handle)
        }
        $focusField.Invoke()
    })
    $window.Add_ContentRendered({
        $focus.Rendered = $true
        $focusField.Invoke()
        $handoff.Start()
    })
    $window.FindName('Save').Add_Click({
        $one = $first.SecurePassword
        $two = $second.SecurePassword
        try {
            $status = Set-MonetFirstPassword $account.Name $one $two
        } catch {
            $status = 'error'
        } finally {
            $one.Dispose()
            $two.Dispose()
        }
        switch ($status) {
            'saved' { $window.DialogResult = $true; return }
            'empty' { $feedback.Text = 'Enter a password or choose Set later.' }
            'mismatch' { $feedback.Text = 'The passwords do not match. Confirm your password again.' }
            'already-set' { $feedback.Text = 'This account already has a password. Choose Set later to keep it.' }
            'rejected' { $feedback.Text = 'Windows declined this password. Try a longer one with letters and numbers.' }
            default { $feedback.Text = 'Windows could not save the password. Try again or choose Set later.' }
        }
        $second.Clear()
        if ($status -eq 'mismatch') { [void]$second.Focus() }
        else { $first.Clear(); [void]$first.Focus() }
    })
    $window.FindName('Skip').Add_Click({ $window.Close() })
    $window.Add_Closing({
        param($sender, $eventArgs)
        if ($sender.DialogResult -ne $true) {
            $answer = [Windows.MessageBox]::Show($sender,
                'Without a password, anyone at this PC can open your Windows account. You can set one later in Settings > Accounts > Sign-in options.',
                'Continue without setting a password?', 'YesNo', 'Warning', 'No')
            $eventArgs.Cancel = $answer -ne 'Yes'
            if ($eventArgs.Cancel) {
                $entered = $first.SecurePassword
                try {
                    $focus.Target = if ($entered.Length) { $second } else { $first }
                    $focusField.Invoke()
                    [void]$focus.Target.Focus()
                } finally { $entered.Dispose() }
            }
        }
    })
    try { [void]$window.ShowDialog() }
    finally { $focus.Closed = $true; $handoff.Stop(); $first.Clear(); $second.Clear() }
    Remove-Item -LiteralPath $RequestPath -Force
}
