# First sign-in can spend a few minutes on Steam and the Game Profile.
# Give WPF its own dispatcher so a waiting installer never freezes the UI.
function Start-MonetSetupProgress {
    $state = [hashtable]::Synchronized(@{ Done = $false; Message = 'Connecting Windows to Monet' })
    $worker = [PowerShell]::Create()
    $space = [runspacefactory]::CreateRunspace()
    try {
        $space.ApartmentState = 'STA'
        $space.ThreadOptions = 'ReuseThread'
        $space.Open()
        $worker.Runspace = $space
        [void]$worker.AddScript({
            param($state)
            Add-Type -AssemblyName PresentationFramework
            if ($state.Done) { return }
            $view = [Windows.Markup.XamlReader]::Parse(@'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        Title="Monet Setup" Width="482" SizeToContent="Height" ResizeMode="NoResize"
        WindowStartupLocation="CenterScreen" Background="#F8F6EF" Foreground="#213E3B"
        FontFamily="Segoe UI" FontSize="15" ShowActivated="False" UseLayoutRounding="True">
    <StackPanel Margin="32,26,32,28">
        <TextBlock Text="Finishing Windows setup" FontFamily="Georgia" FontSize="28"/>
        <TextBlock Name="Stage" Margin="0,14,0,10" FontWeight="SemiBold" Foreground="#235C53"/>
        <ProgressBar Height="6" Foreground="#235C53" Background="#DEE8E1"
                     BorderThickness="0" IsIndeterminate="True"/>
        <TextBlock Margin="0,16,0,0" TextWrapping="Wrap"
                   Text="Keep this PC on. Monet will let you know when Windows is ready."/>
    </StackPanel>
</Window>
'@)
            $label = $view.FindName('Stage')
            $label.Text = $state.Message
            $timer = [Windows.Threading.DispatcherTimer]::new()
            $timer.Interval = [TimeSpan]::FromMilliseconds(250)
            $timer.Add_Tick({
                if ($state.Done) { $view.Close() }
                else { $label.Text = $state.Message }
            })
            $timer.Start()
            try { [void]$view.ShowDialog() }
            finally { $timer.Stop() }
        }).AddArgument($state)
        $task = $worker.BeginInvoke()
        return @{ State = $state; Worker = $worker; Space = $space; Task = $task }
    } catch {
        $worker.Dispose()
        $space.Dispose()
        Write-Warning 'Setup will continue without the progress window.'
    }
}

function Stop-MonetSetupProgress($ProgressWindow) {
    if (-not $ProgressWindow) { return }
    $ProgressWindow.State.Done = $true
    try { [void]$ProgressWindow.Worker.EndInvoke($ProgressWindow.Task) }
    catch { Write-Warning 'The setup progress window closed early.' }
    finally {
        $ProgressWindow.Worker.Dispose()
        $ProgressWindow.Space.Dispose()
    }
}
